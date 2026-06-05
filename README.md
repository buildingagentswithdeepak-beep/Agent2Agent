# Agent-to-Agent Communication App

This project demonstrates **Agent2Agent (A2A) protocol** communication using two agents built on FastAPI + Uvicorn.

---

## Billing Insight Demo (Primary Demo)

**Scenario:** *"Why did Azure usage spike in November 2025?"*

Two agents collaborate to answer an enterprise billing question:

| Agent | Role | Port |
|-------|------|------|
| **BillingInsightOrchestrator** (Agent 1) | User-facing. Parses natural language, delegates to Agent 2, synthesizes business insights. | `9999` |
| **UsageAnalysisAgent** (Agent 2) | Specialist. Executes deterministic billing analytics (SQL/Redis), returns structured JSON. | `9998` |

### Agent Architecture

```
User
 │
 ▼
BillingInsightOrchestrator  (Agent 1 — port 9999)
 │  GET  /.well-known/agent-card.json
 │  POST /   ─────► dispatches on method (message/send | message/stream)
 │
 │  A2A call via agent-framework-a2a  →  POST /  (JSON-RPC 2.0)
 ▼
UsageAnalysisAgent  (Agent 2 — port 9998)
 │  GET  /.well-known/agent-card.json
 │  POST /   ─────► dispatches on method (message/send | message/stream)
```

### A2A Contract

**Agent 1 → Agent 2** (`AnalysisRequest`):
```json
{
  "taskType": "usage_analysis",
  "timeWindow": "2025-11",
  "dimensions": ["SubscriptionId", "ServiceName", "MeterId"],
  "metrics": ["TotalQuantity", "TotalExternalCharges", "MoMChangePct"]
}
```

**Agent 2 → Agent 1** (`AnalysisResponse`):
```json
{
  "status": "ok",
  "source": "mock",
  "timeWindow": "2025-11",
  "summary": { "MoMChangePct": 90.1, "TotalExternalCharges": 28700, ... },
  "results": [{ "ServiceName": "Virtual Machines (D16s_v5)", ... }],
  "notes": "..."
}
```

Agent 2 also supports **Redis queries** (`taskType: "redis_fetch"`) for cached/pre-computed results.

---

## Setup

1. Create and activate a Python virtual environment:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate   # Windows
   source .venv/bin/activate  # Linux/macOS
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env`:
   ```bash
   copy .env.example .env
   ```

---

## Run the Billing Demo

### Terminal 1 — Start Agent 2 (UsageAnalysisAgent)
```bash
uvicorn agents.usage_analysis_agent:app --host 127.0.0.1 --port 9998
```

### Terminal 2 — Start Agent 1 (BillingInsightOrchestrator)
```bash
uvicorn agents.billing_orchestrator_agent:app --host 127.0.0.1 --port 9999
```

### Terminal 3 — Run the Demo Client
```bash
python -m agents.billing_demo_client
```

Expected output:
- Agent cards discovered for both agents
- Non-streaming answer: billing spike analysis with top contributors
- Streaming answer: step-by-step orchestration trace followed by full insight
- Redis cache query result

---

## API Endpoints

### BillingInsightOrchestrator (port 9999)
| Method | Path | Description |
|--------|------|-------------|
| `GET`  | `/.well-known/agent-card.json` | Agent discovery |
| `POST` | `/` | Dispatches `message/send` or `message/stream` |

### UsageAnalysisAgent (port 9998)
| Method | Path | Description |
|--------|------|-------------|
| `GET`  | `/.well-known/agent-card.json` | Agent discovery |
| `POST` | `/` | Dispatches `message/send` or `message/stream` |

---

## Hello Service Demo (Original)

The original minimal A2A demo is still available:

- `agents/hello_service_agent.py` — Agent A (port 9999)
- `agents/coordinator_agent.py` — Agent B caller

```bash
uvicorn agents.hello_service_agent:app --host 127.0.0.1 --port 9999
python -m agents.coordinator_agent --prompt "hello"
```

---

## VS Code

Run tasks from `.vscode/tasks.json`:
- `Run UsageAnalysisAgent (Agent 2 — port 9998)`
- `Run BillingOrchestratorAgent (Agent 1 — port 9999)`
- `Run Billing Demo Client`
- `Run HelloServiceAgent`
- `Run CoordinatorAgent`

## Project Structure

```
agents/
├── models.py                    # Business contract models (AnalysisRequest/Response)
├── usage_analysis_agent.py      # Agent 2 — specialist analytics (port 9998)
├── billing_orchestrator_agent.py # Agent 1 — orchestrator (port 9999)
├── billing_demo_client.py       # Demo runner (A2AAgent + A2ACardResolver)
├── hello_service_agent.py       # Original Agent A
└── coordinator_agent.py         # Original Agent B
```
