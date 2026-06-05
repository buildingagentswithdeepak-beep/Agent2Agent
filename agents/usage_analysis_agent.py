"""
Agent 2 — Usage Analysis Agent
------------------------------
Non-user-facing specialist. Accepts structured AnalysisRequest messages from
Agent 1 via A2A protocol, executes deterministic analytics against mock
billing data (and an in-memory Redis store), and returns AnalysisResponse JSON.

Run:
    uvicorn agents.usage_analysis_agent:app --host 127.0.0.1 --port 9998
"""
from __future__ import annotations

import json
import os
from uuid import uuid4

from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentSkill,
    Message,
    Part,
    Role,
    SendMessageSuccessResponse,
    TextPart,
)
from fastapi import FastAPI, Request, Response
from fastapi.responses import StreamingResponse

from agents.models import AnalysisRequest, AnalysisResponse

# ---------------------------------------------------------------------------
# Mock billing data – monthly Azure usage Jan-Nov 2025
# Each entry: TotalQuantity (compute hours), TotalExternalCharges (USD)
# November shows a clear spike driven by new VM fleet + storage expansion.
# ---------------------------------------------------------------------------
BILLING_DATA: dict[str, dict] = {
    "2025-01": {"TotalQuantity": 44_200, "TotalExternalCharges": 12_300},
    "2025-02": {"TotalQuantity": 43_800, "TotalExternalCharges": 12_100},
    "2025-03": {"TotalQuantity": 46_500, "TotalExternalCharges": 13_000},
    "2025-04": {"TotalQuantity": 47_100, "TotalExternalCharges": 13_400},
    "2025-05": {"TotalQuantity": 48_900, "TotalExternalCharges": 13_900},
    "2025-06": {"TotalQuantity": 50_200, "TotalExternalCharges": 14_200},
    "2025-07": {"TotalQuantity": 51_400, "TotalExternalCharges": 14_600},
    "2025-08": {"TotalQuantity": 51_900, "TotalExternalCharges": 14_700},
    "2025-09": {"TotalQuantity": 52_300, "TotalExternalCharges": 14_900},
    "2025-10": {"TotalQuantity": 53_100, "TotalExternalCharges": 15_100},
    # ↑↑ November spike – new VM fleet (sub-A) + blob storage expansion (sub-B) ↑↑
    "2025-11": {"TotalQuantity": 89_400, "TotalExternalCharges": 28_700},
}

# Top contributors explaining the November spike
NOVEMBER_CONTRIBUTORS = [
    {
        "SubscriptionId": "sub-A-prod",
        "ServiceName": "Virtual Machines (D16s_v5)",
        "MeterId": "vm-d16s-v5-eastus",
        "TotalQuantity": 22_800,
        "TotalExternalCharges": 8_450,
        "MoMChangePct": 312.5,
        "Notes": "New 8-node inference cluster deployed Oct 29 for ML workloads",
    },
    {
        "SubscriptionId": "sub-A-prod",
        "ServiceName": "Virtual Machines (D8s_v5)",
        "MeterId": "vm-d8s-v5-eastus",
        "TotalQuantity": 5_760,
        "TotalExternalCharges": 1_920,
        "MoMChangePct": 95.1,
        "Notes": "Scale-out of existing API tier from 4 → 8 nodes",
    },
    {
        "SubscriptionId": "sub-B-data",
        "ServiceName": "Azure Blob Storage (Hot)",
        "MeterId": "blob-hot-eastus",
        "TotalQuantity": 8_400,  # GB
        "TotalExternalCharges": 4_200,
        "MoMChangePct": 280.0,
        "Notes": "Data lake ingestion pipeline started; ~8.4 TB added in Nov",
    },
    {
        "SubscriptionId": "sub-B-data",
        "ServiceName": "Azure Data Factory",
        "MeterId": "adf-pipeline-runs",
        "TotalQuantity": 2_100,
        "TotalExternalCharges": 1_890,
        "MoMChangePct": 420.0,
        "Notes": "New ETL pipelines running hourly for data lake project",
    },
    {
        "SubscriptionId": "sub-C-dev",
        "ServiceName": "Azure SQL Database (General Purpose)",
        "MeterId": "sql-gp-8vcore",
        "TotalQuantity": 720,
        "TotalExternalCharges": 2_100,
        "MoMChangePct": 44.0,
        "Notes": "Scaled up from 4 vCore to 8 vCore for reporting workload",
    },
]

# ---------------------------------------------------------------------------
# In-memory Redis simulation
# Represents cached/pre-computed results Agent 2 can retrieve via redis_fetch
# ---------------------------------------------------------------------------
REDIS_STORE: dict[str, str] = {
    "billing:2025-11:summary": json.dumps({
        "month": "2025-11",
        "totalCharges": 28_700,
        "prevMonthCharges": 15_100,
        "momChangePct": 90.1,
        "topService": "Virtual Machines (D16s_v5)",
        "cachedAt": "2025-12-01T00:05:00Z",
    }),
    "billing:2025-10:summary": json.dumps({
        "month": "2025-10",
        "totalCharges": 15_100,
        "prevMonthCharges": 14_900,
        "momChangePct": 1.3,
        "cachedAt": "2025-11-01T00:05:00Z",
    }),
    "billing:last-spike": json.dumps({
        "month": "2025-11",
        "detected": True,
        "rootCause": "VM fleet + data lake launch",
    }),
}


# ---------------------------------------------------------------------------
# Analytics helpers
# ---------------------------------------------------------------------------

def _run_usage_analysis(req: AnalysisRequest) -> AnalysisResponse:
    """Execute month-over-month usage analysis for the requested time window."""
    tw = req.timeWindow  # e.g. "2025-11"
    current = BILLING_DATA.get(tw)
    if not current:
        return AnalysisResponse(
            status="no_data",
            source="mock",
            timeWindow=tw,
            notes=f"No billing data available for {tw}.",
        )

    # Derive previous month
    year, month = int(tw[:4]), int(tw[5:])
    prev_month = month - 1
    prev_year = year
    if prev_month == 0:
        prev_month = 12
        prev_year -= 1
    prev_tw = f"{prev_year}-{prev_month:02d}"
    prev = BILLING_DATA.get(prev_tw, {})

    prev_charges = prev.get("TotalExternalCharges", 0)
    curr_charges = current["TotalExternalCharges"]
    mom_pct = round((curr_charges - prev_charges) / prev_charges * 100, 1) if prev_charges else 0

    summary = {
        "timeWindow": tw,
        "TotalQuantity": current["TotalQuantity"],
        "TotalExternalCharges": curr_charges,
        "PrevMonthCharges": prev_charges,
        "MoMChangePct": mom_pct,
        "isSpike": mom_pct > 15,
    }

    contributors = NOVEMBER_CONTRIBUTORS if tw == "2025-11" else []

    return AnalysisResponse(
        status="ok",
        source="mock",
        timeWindow=tw,
        results=contributors,
        summary=summary,
        notes=(
            f"Analysis based on mock billing data. "
            f"MoM change {mom_pct:+.1f}% vs {prev_tw}."
        ),
    )


def _run_redis_fetch(req: AnalysisRequest) -> AnalysisResponse:
    """Retrieve pre-computed results from the in-memory Redis store."""
    redis_params = req.redis or {}
    lookup_key = getattr(redis_params, "lookupKey", None)
    key_pattern = getattr(redis_params, "keyPattern", None)

    if lookup_key and lookup_key in REDIS_STORE:
        value = json.loads(REDIS_STORE[lookup_key])
        return AnalysisResponse(
            status="ok",
            source="redis",
            timeWindow=req.timeWindow,
            results=[value],
            notes=f"Retrieved cached result for key '{lookup_key}'.",
        )

    if key_pattern:
        matched = {k: json.loads(v) for k, v in REDIS_STORE.items() if k.startswith(key_pattern.rstrip("*"))}
        if matched:
            return AnalysisResponse(
                status="ok",
                source="redis",
                timeWindow=req.timeWindow,
                results=list(matched.values()),
                notes=f"Retrieved {len(matched)} key(s) matching pattern '{key_pattern}'.",
            )

    return AnalysisResponse(
        status="no_data",
        source="redis",
        timeWindow=req.timeWindow,
        notes="No matching keys found in Redis store.",
    )


def _dispatch(req: AnalysisRequest) -> AnalysisResponse:
    if req.taskType in ("usage_analysis",):
        return _run_usage_analysis(req)
    elif req.taskType in ("redis_fetch", "redis_lookup"):
        return _run_redis_fetch(req)
    else:
        return AnalysisResponse(
            status="error",
            source="mock",
            timeWindow=req.timeWindow,
            notes=f"Unknown taskType: '{req.taskType}'.",
        )


# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------

def build_agent_card(base_url: str) -> AgentCard:
    return AgentCard(
        name="UsageAnalysisAgent",
        description=(
            "Specialist agent that executes deterministic Azure billing analytics. "
            "Accepts structured AnalysisRequest messages and returns structured JSON results "
            "with usage metrics, MoM deltas, top contributors, and spike detection."
        ),
        version="1.0.0",
        url=base_url,
        default_input_modes=["application/json"],
        default_output_modes=["application/json"],
        capabilities=AgentCapabilities(streaming=True),
        skills=[
            AgentSkill(
                id="usage_analysis",
                name="Usage Analysis",
                description="Compute month-over-month Azure usage metrics, detect spikes, identify top contributors.",
                tags=["billing", "analytics", "azure", "usage", "cost"],
                examples=[
                    '{"taskType":"usage_analysis","timeWindow":"2025-11","dimensions":["SubscriptionId","ServiceName"],"metrics":["TotalQuantity","TotalExternalCharges"]}',
                ],
            ),
            AgentSkill(
                id="redis_fetch",
                name="Redis Fetch",
                description="Retrieve pre-computed or cached billing results from the Redis-backed memory store.",
                tags=["redis", "cache", "memory", "billing"],
                examples=[
                    '{"taskType":"redis_fetch","timeWindow":"2025-11","redis":{"lookupKey":"billing:2025-11:summary"}}',
                ],
            ),
        ],
    )


def create_app() -> FastAPI:
    app = FastAPI(title="UsageAnalysisAgent", version="1.0.0")
    host = os.getenv("ANALYSIS_AGENT_HOST", "127.0.0.1")
    port = os.getenv("ANALYSIS_AGENT_PORT", "9998")
    base_url = os.getenv("ANALYSIS_AGENT_BASE_URL", f"http://{host}:{port}")

    agent_card = build_agent_card(base_url)

    @app.get("/.well-known/agent-card.json")
    async def get_agent_card() -> Response:
        return Response(
            content=agent_card.model_dump_json(by_alias=True, exclude_none=True),
            media_type="application/json",
        )

    @app.post("/")
    async def handle_rpc(request: Request) -> Response:
        body = await request.json()
        method = body.get("method")
        rpc_id = body.get("id")
        try:
            text = body["params"]["message"]["parts"][0]["text"]
            req = AnalysisRequest(**json.loads(text))
        except Exception as exc:
            err = AnalysisResponse(
                status="error", source="mock", timeWindow="unknown",
                notes=f"Failed to parse AnalysisRequest: {exc}",
            )
            result_text = err.model_dump_json()
        else:
            result_text = _dispatch(req).model_dump_json()

        msg = Message(
            role=Role.agent,
            parts=[Part(root=TextPart(text=result_text))],
            message_id=str(uuid4()),
        )
        resp = SendMessageSuccessResponse(id=rpc_id, result=msg)
        payload = resp.model_dump_json(by_alias=True, exclude_none=True)

        if method == "message/stream":
            async def gen():
                yield f"data: {payload}\n\n"
            return StreamingResponse(gen(), media_type="text/event-stream")
        return Response(content=payload, media_type="application/json")

    return app


app = create_app()
