"""INPUT GUARDRAIL: stop before any AI runs if the photo can't be used."""
import os
import cv2
from agents import Agent, GuardrailFunctionOutput, RunContextWrapper, input_guardrail
from core.context import ScreenCtx

MIN_SIDE = 300        # pixels
MIN_SHARPNESS = 40    # Laplacian variance; low = blurry. The sample strip scores 61.

@input_guardrail
async def photo_guardrail(ctx: RunContextWrapper[ScreenCtx], agent: Agent, user_input) -> GuardrailFunctionOutput:
    path = ctx.context.image
    img = cv2.imread(path) if os.path.exists(path) else None
    problem = None
    if img is None:
        problem = "The file is not a readable image. Upload a JPG or PNG photo."
    elif min(img.shape[:2]) < MIN_SIDE:
        problem = "The photo is too small. Move closer and retake it."
    else:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        sharpness = cv2.Laplacian(gray, cv2.CV_64F).var()
        ctx.context.trace.append(f"photo sharpness = {sharpness:.0f}")
        if sharpness < MIN_SHARPNESS:
            problem = "The photo looks blurry. Hold the phone steady and retake it."
    return GuardrailFunctionOutput(output_info=problem, tripwire_triggered=problem is not None)
