# Geniffy MCP Setup Guide (Buildathon "Built With Geniffy" Workflow)

In addition to ORION's runtime Python SDK integration (`services/memory/src/orion_memory`), ORION developers connect their coding agent directly to **Geniffy's official MCP server** (`https://api.geniffy.com/mcp`) following official guidance at <https://docs.geniffy.com/mcp>.

---

## 1. Shared Project Memory Strategy (Path 2 — Project-Scoped Key)

To share project context across multiple coding agents (for example Antigravity CLI, Claude Code, Cursor, Codex, or OpenCode) **without exposing personal spaces or ORION's backend account key**:

1. Create a **dedicated project-scoped API key** in the Geniffy dashboard scoped strictly to the ORION development project space (separate from the backend runtime `GENIFFY_API_KEY` used by ORION API/Celery workers).
2. Store that key only in your local user environment (`GENIFFY_PROJECT_MCP_KEY`), never in `.git`, `.env.example`, frontend env vars, or screenshots.

---

## 2. Official Setup Methods

### Option A: Official Geniffy CLI Setup

```bash
npx geniffy-cli setup
```

Select **Path 2 (Shared Project Space)** when prompted and supply your **project-scoped key** so the coding environment points to `https://api.geniffy.com/mcp`.

### Option B: Manual `.mcp.json` / Client Configuration

Copy [.mcp.json.example](../.mcp.json.example) to `.mcp.json` locally (make sure `.mcp.json` remains gitignored / untracked if containing local tokens, or reference `${GENIFFY_PROJECT_MCP_KEY}`):

```json
{
  "mcpServers": {
    "geniffy": {
      "type": "http",
      "url": "https://api.geniffy.com/mcp",
      "headers": {
        "Authorization": "Bearer ${GENIFFY_PROJECT_MCP_KEY}"
      }
    }
  }
}
```

---

## 3. Developer Verification Checklist

Once connected and authenticated with a real key in your coding agent:

1. **Verify MCP Tools Active:** Confirm Geniffy tools (`briefing`, `search`, `fetch`, `ask`, `list_memories`, `remember`, `correct`, `forget`) appear cleanly alongside existing tools.
2. **Retrieve Project Briefing:** Ask the coding agent to call `briefing` for the ORION project space.
3. **Search Historical Decision:** Use `search` to inspect an existing architecture decision (e.g., `normalize_database_url` or transactional outbox).
4. **Save New Decision / Failed Approach:** Use `remember` to record an engineering decision and a failed approach.
5. **Fresh Session Retrieval:** Start a brand-new coding-agent session with empty chat history and retrieve that exact note via `briefing` / `search` / `fetch`.
6. **Capture Sanitized Evidence:** Save screenshots of the connected MCP server, briefing output, memory save, and fresh-session retrieval with all authorization headers and keys masked.
