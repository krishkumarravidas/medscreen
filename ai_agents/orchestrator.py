"""Runs ONE complete screening: agents gather facts -> safety net -> rule verdict -> explanation.

App and command line both call run_screening(image) and get back a dict.
"""
import json
import asyncio
from contextlib import AsyncExitStack
from agents import Runner, InputGuardrailTripwireTriggered, OutputGuardrailTripwireTriggered
from core.context import ScreenCtx
from core.ocr import read_strip
from core.checks import load_medicines, identify_drug, check_expiry, check_alerts, verdict
from ai_agents.definitions import build_agents
from ai_agents.tools import check_alert_documents
from guardrails.web_filter import filter_research
from guardrails.wording_check import strip_think
from mcp_servers.exa import connect_exa

MEDS = load_medicines()
FALLBACK = ("Result: {v}. This is an automatic preliminary screen, not a lab test. "
            "Please confirm with a pharmacist or a drug-testing lab.")

def result(ctx, explanation, leads=()):
    return {"verdict": ctx.verdict, "reasons": ctx.reasons, "explanation": explanation,
            "research_leads": list(leads), "trace": ctx.trace,
            "doc_hits": ctx.doc_hits, "doc_leads": ctx.doc_leads, "related_alerts": ctx.related_alerts,
            "state": {"drug": ctx.drug, "batch": ctx.batch, "expiry": ctx.expiry, "status": ctx.status}}

async def screen(image, alerts_path="data/alerts.csv"):
    ctx = ScreenCtx(image=image, alerts_path=alerts_path)
    async with AsyncExitStack() as stack:
        exa = await connect_exa(stack, ctx)
        orchestrator, explainer = build_agents(exa)

        # 1) agents gather the facts
        try:
            await Runner.run(orchestrator, "Screen the medicine strip photo.", context=ctx, max_turns=12)
        except InputGuardrailTripwireTriggered as e:
            ctx.verdict = "CANNOT_ASSESS"
            ctx.reasons = [e.guardrail_result.output.output_info]
            ctx.trace.append("input guardrail stopped the run")
            return result(ctx, ctx.reasons[0])
        except Exception as e:
            ctx.trace.append(f"orchestrator stopped early: {e}")

        # 2) safety net: code guarantees these, whatever the AI did
        if not ctx.status:
            ctx.trace.append("(AI never read the strip - reading it now)")
            r = read_strip(image)
            ctx.batch, ctx.expiry, ctx.status = r["batch"], r["expiry"], r["status"]
            ctx.labels_found = r["labels_found"]
        if not ctx.drug_checked:
            # always look for a medicine name: it tells "unreadable strip" apart from "not a strip"
            ctx.trace.append("(medicine name not checked yet - checking it now)")
            name, score = identify_drug(image, MEDS)
            ctx.drug, ctx.drug_score, ctx.drug_checked = (name if score >= 85 else None), score, True
            ctx.trace.append(f"identify_drug -> {ctx.drug} (score {score})")
        if ctx.expiry and ctx.expiry_info is None:
            ctx.trace.append("(AI skipped check_expiry - ran it anyway)")
            ctx.expiry_info = check_expiry(ctx.expiry)
        if ctx.batch and ctx.alert_hits is None:
            ctx.trace.append("(AI skipped check_alerts - ran it anyway)")
            ctx.alert_hits = check_alerts(ctx.batch, ctx.drug, alerts_path)
        if ctx.batch and not ctx.docs_checked:
            ctx.trace.append("(AI skipped search_alert_documents - ran it anyway)")
            check_alert_documents(ctx)

        # 3) verdict: fixed rules, not the AI.
        #    Verified rows from the CDSCO documents (RAG) count as alert matches, like alerts.csv.
        doc_alerts = [{"drug": h["row"][:80], "alert_month": h["published"],
                       "alert_type": f"CDSCO document '{h['document']}', page {h['page']}"}
                      for h in ctx.doc_hits]
        confirmed = ctx.status.startswith("ALL FIELDS READ - CONFIRMED")
        ctx.verdict, ctx.reasons = verdict(ctx.batch, ctx.expiry, ctx.expiry_info,
                                           (ctx.alert_hits or []) + doc_alerts, confirmed, ctx.drug,
                                           ctx.labels_found)

        # 4) web research is shown as leads only; it never changes the verdict
        leads = filter_research(ctx.research) if ctx.research else []

        # 5) explanation, checked by the output guardrail
        #    RAG "augment" step: the retrieved alert rows are given to the Explainer as facts
        facts = {"verdict": ctx.verdict, "reasons": ctx.reasons, "drug": ctx.drug,
                 "batch": ctx.batch, "expiry": ctx.expiry,
                 "official_alert_rows_for_this_batch": [h["row"] for h in ctx.doc_hits][:3],
                 "alerts_for_similar_medicines_same_ingredient_other_batches": len(ctx.related_alerts)}
        try:
            out = await Runner.run(explainer, json.dumps(facts, default=str), context=ctx, max_turns=2)
            explanation = strip_think(out.final_output)
        except OutputGuardrailTripwireTriggered as e:
            ctx.trace.append(f"output guardrail blocked the explanation: {e.guardrail_result.output.output_info}")
            explanation = FALLBACK.format(v=ctx.verdict)
        except Exception as e:
            ctx.trace.append(f"explainer failed: {e}")
            explanation = FALLBACK.format(v=ctx.verdict)

        return result(ctx, explanation, leads)

def run_screening(image, alerts_path="data/alerts.csv"):
    """Normal (non-async) function so Streamlit can call it."""
    return asyncio.run(screen(image, alerts_path))
