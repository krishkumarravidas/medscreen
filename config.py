import os
from dotenv import load_dotenv
from openai import AsyncOpenAI
from agents import OpenAIChatCompletionsModel, set_tracing_disabled

load_dotenv()                 # reads the .env file into environment variables
set_tracing_disabled(True)    # tracing would try to upload to OpenAI; we stay fully local

MODEL_NAME = os.getenv("MODEL_NAME", "qwen3")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/v1")
EXA_API_KEY = os.getenv("EXA_API_KEY", "")

# Ollama speaks the OpenAI API at /v1. The api_key is required by the library but Ollama ignores it.
client = AsyncOpenAI(base_url=OLLAMA_URL, api_key="ollama")
MODEL = OpenAIChatCompletionsModel(model=MODEL_NAME, openai_client=client)

# RAG: embedding model (in Ollama) and where the vector database is stored
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
CHROMA_DIR = os.getenv("CHROMA_DIR", "data/chroma")
ALERT_DOCS_DIR = "data/alert_docs"

# Only web results from these sites are shown to the user (a guardrail, see guardrails/web_filter.py)
TRUSTED_DOMAINS = ("cdsco.gov.in", "mohfw.gov.in", "who.int", "fda.gov", "gov.in")