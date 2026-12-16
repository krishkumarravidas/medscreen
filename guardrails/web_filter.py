"""WEB RESULTS GUARDRAIL: only lines from the Researcher (Exa MCP) whose link is on a
trusted government / health domain are shown. They never change the verdict."""
import re
from urllib.parse import urlparse
from config import TRUSTED_DOMAINS

URL = re.compile(r"https?://[^\s|)]+")

def filter_research(text: str) -> list[str]:
    keep = []
    for line in text.splitlines():
        for u in URL.findall(line):
            host = (urlparse(u).hostname or "").lower()
            if any(host == d or host.endswith("." + d) for d in TRUSTED_DOMAINS):
                keep.append(line.strip())
                break
    return keep
