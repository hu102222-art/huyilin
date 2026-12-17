"""Read-only local MCP interface; no account credentials or library writes."""
import json
from pydantic import BaseModel
from mcp.server.fastmcp import FastMCP
from radar import DEFAULT_CONFIG, probe_zotero, render, shortlist

app = FastMCP("airway-paper-radar")

class Status(BaseModel):
    ok: bool
    detail: str

@app.tool()
def radar_status() -> Status:
    """Check that the radar MCP process is running, without network or file access."""
    return Status(ok=True, detail="airway-paper-radar")

@app.tool()
def zotero_status() -> Status:
    """Test the Zotero Desktop local API on this host without exposing item contents."""
    return Status(**probe_zotero())

@app.tool()
def airway_paper_candidates(days: int = 14, limit: int = 3) -> str:
    """Return a verified-source candidate list plus questions to use during paper review."""
    if not 1 <= days <= 90 or not 1 <= limit <= 10:
        raise ValueError("days: 1–90; limit: 1–10")
    cfg = json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    return render(shortlist(cfg, days)[:limit])

if __name__ == "__main__":
    app.run(transport="stdio")
