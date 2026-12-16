"""The four AGENTS and which tools / guardrails each one gets.

  Orchestrator (main)  -> Reader (agent as tool), check_expiry, check_alerts,
                          search_alert_documents (RAG), search_recalls -> Researcher (Exa MCP)
  Explainer            -> writes the customer message
"""
from agents import Agent, Runner, RunContextWrapper, function_tool
from config import MODEL
from core.context import ScreenCtx
from ai_agents.tools import (read_strip_fields, identify_drug, check_expiry, check_alerts,
                             search_alert_documents)
from guardrails.photo_check import photo_guardrail
from guardrails.wording_check import safe_wording_guardrail

NO_THINK = " /no_think"

def build_agents(exa_server=None):
    reader = Agent[ScreenCtx](
        name="Reader",
        instructions=("Call read_strip_fields exactly once - never retry it, even if it found nothing. "
                      "Then call identify_drug once. "
                      "Then reply with one line: drug, batch, expiry." + NO_THINK),
        tools=[read_strip_fields, identify_drug],
        model=MODEL,
    )

    researcher = None
    if exa_server is not None:
        researcher = Agent[ScreenCtx](
            name="Researcher",
            instructions=(
                "Search the web for official recall, ban or 'not of standard quality' (NSQ) "
                "alerts for the medicine and batch given. Prefer cdsco.gov.in. Search at most twice. "
                "Reply with at most 5 lines, each exactly: <url> | <one-line finding> | batch mentioned: yes/no. "
                "If nothing relevant is found, reply NOTHING FOUND. Never invent links." + NO_THINK),
            mcp_servers=[exa_server],
            model=MODEL,
        )

    @function_tool
    async def search_recalls(ctx: RunContextWrapper[ScreenCtx]) -> str:
        """Search the web for official recall or NSQ alerts for this medicine and batch. Call once, after the strip was read."""
        c = ctx.context
        if researcher is None:
            return "web search is not configured"
        if not c.drug:
            return "skipped: medicine name unknown"
        result = await Runner.run(researcher, f"Medicine: {c.drug}. Batch: {c.batch}.",
                                  context=c, max_turns=6)
        c.research = str(result.final_output)
        c.trace.append("search_recalls -> researcher finished")
        return c.research

    tools = [
        reader.as_tool(tool_name="read_and_identify",
                       tool_description="Read batch, expiry and medicine name from the strip photo. Call this first."),
        check_expiry,
        check_alerts,
        search_alert_documents,
    ]
    if researcher is not None:
        tools.append(search_recalls)

    orchestrator = Agent[ScreenCtx](
        name="Orchestrator",
        instructions=(
            "You coordinate a medicine-strip screening. "
            "1) Call read_and_identify. "
            "2) If a batch and expiry were read, call check_expiry, check_alerts and "
            "search_alert_documents. "
            "3) If search_recalls is available and the medicine is known, call it once. "
            "Then reply with the single word DONE. "
            "Never decide whether a medicine is genuine or fake." + NO_THINK),
        tools=tools,
        input_guardrails=[photo_guardrail],
        model=MODEL,
    )

    explainer = Agent[ScreenCtx](
        name="Explainer",
        instructions=(
            "Explain a medicine screening result to a customer in 2 or 3 simple sentences. "
            "Start with: 'Result: <verdict>.' using the verdict exactly as given. "
            "Use only the facts given. If official_alert_rows_for_this_batch is not empty, say in plain words "
            "what the official alert says about this batch. Alerts for similar medicines (same ingredient, other brands or batches) "
            "do NOT mean this batch is affected; mention them only as a reason to be careful. Do not use the words genuine, fake, counterfeit, authentic or original, "
            "and never say it is safe to take. End by saying this is a preliminary screen and to "
            "confirm with a pharmacist or a drug-testing lab." + NO_THINK),
        output_guardrails=[safe_wording_guardrail],
        model=MODEL,
    )
    return orchestrator, explainer