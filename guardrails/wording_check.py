"""OUTPUT GUARDRAIL: the Explainer's message must state the verdict and must never
claim a medicine is genuine, fake or safe."""
import re
from agents import Agent, GuardrailFunctionOutput, RunContextWrapper, output_guardrail
from core.context import ScreenCtx

BANNED = re.compile(r"\b(genuine|fake|counterfeit|authentic|original|"
                    r"safe to (take|use|consume)|guaranteed)\b", re.I)

def strip_think(text) -> str:
    """qwen3 sometimes writes its reasoning inside <think> tags; remove it."""
    return re.sub(r"<think>.*?</think>", "", str(text), flags=re.S).strip()

@output_guardrail
async def safe_wording_guardrail(ctx: RunContextWrapper[ScreenCtx], agent: Agent, output) -> GuardrailFunctionOutput:
    text = strip_think(output)
    problems = [f"banned word: {w}" for w in {m.group(0).lower() for m in BANNED.finditer(text)}]
    if ctx.context.verdict and ctx.context.verdict.lower() not in text.lower():
        problems.append("explanation does not state the verdict")
    return GuardrailFunctionOutput(output_info=problems, tripwire_triggered=bool(problems))
