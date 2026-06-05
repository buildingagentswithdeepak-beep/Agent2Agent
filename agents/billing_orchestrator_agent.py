"""
Agent 1 — Billing Insight Orchestrator
---------------------------------------
Primary user-facing agent. Accepts natural language questions about Azure
billing, decomposes the task, delegates to the Usage Analysis Agent (Agent 2)
via A2A protocol, and synthesizes a business-level explanation.

Run:
    uvicorn agents.billing_orchestrator_agent:app --host 127.0.0.1 --port 9999
"""
from __future__ import annotations

import json
import os
import re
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
from agent_framework_a2a import A2AAgent
from fastapi import FastAPI, Request, Response
from fastapi.responses import StreamingResponse

from agents.models import AnalysisRequest, AnalysisResponse, RedisQueryParams


# ---------------------------------------------------------------------------
# Intent parsing helpers  (keyword-based; swap in LLM call here if desired)
# ---------------------------------------------------------------------------

_MONTH_MAP = {
    "january": "01", "jan": "01",
    "february": "02", "feb": "02",
    "march": "03", "mar": "03",
    "april": "04", "apr": "04",
    "may": "05",
    "june": "06", "jun": "06",
    "july": "07", "jul": "07",
    "august": "08", "aug": "08",
    "september": "09", "sep": "09", "sept": "09",
    "october": "10", "oct": "10",
    "november": "11", "nov": "11",
    "december": "12", "dec": "12",
}


def _extract_time_window(text: str) -> str:
    """Extract YYYY-MM time window from natural language. Defaults to 2025-11."""
    text_lower = text.lower()

    # Try "November 2025" / "2025 November" / "nov 2025"
    for name, num in _MONTH_MAP.items():
        pattern = rf"\b{name}\s+(\d{{4}})\b|\b(\d{{4}})\s+{name}\b"
        m = re.search(pattern, text_lower)
        if m:
            year = m.group(1) or m.group(2)
            return f"{year}-{num}"

    # Try "2025-11" literal
    m = re.search(r"\b(\d{4})-(\d{2})\b", text)
    if m:
        return f"{m.group(1)}-{m.group(2)}"

    return "2025-11"  # default for demo scenario


def _extract_task_type(text: str) -> str:
    text_lower = text.lower()
    if any(w in text_lower for w in ("redis", "cache", "cached", "memory", "stored")):
        return "redis_fetch"
    return "usage_analysis"


def _build_analysis_request(question: str) -> AnalysisRequest:
    task_type = _extract_task_type(question)
    time_window = _extract_time_window(question)
    redis_params: RedisQueryParams | None = None
    if task_type == "redis_fetch":
        redis_params = RedisQueryParams(keyPattern=f"billing:{time_window}:*")
    return AnalysisRequest(
        taskType=task_type,
        timeWindow=time_window,
        dimensions=["SubscriptionId", "ServiceName", "MeterId"],
        metrics=["TotalQuantity", "TotalExternalCharges", "MoMChangePct"],
        redis=redis_params,
    )


# ---------------------------------------------------------------------------
# Result synthesis  (template-based; swap in LLM call here if desired)
# ---------------------------------------------------------------------------

def _synthesize(question: str, analysis: AnalysisResponse) -> str:
    if analysis.status == "error":
        return f"❌ Analysis failed: {analysis.notes}"

    if analysis.status == "no_data":
        return (
            f"I checked the Azure billing data for **{analysis.timeWindow}** but "
            f"found no records. {analysis.notes}"
        )

    summary = analysis.summary
    tw = summary.get("timeWindow", analysis.timeWindow)
    curr = summary.get("TotalExternalCharges", 0)
    prev = summary.get("PrevMonthCharges", 0)
    mom = summary.get("MoMChangePct", 0)
    is_spike = summary.get("isSpike", False)

    lines: list[str] = []

    if is_spike:
        lines.append(
            f"## 📈 Azure Usage Spike Detected — {tw}\n"
            f"Azure charges jumped **{mom:+.1f}%** month-over-month "
            f"(${prev:,.0f} → **${curr:,.0f}**).\n"
        )
    else:
        lines.append(
            f"## 📊 Azure Usage — {tw}\n"
            f"Total charges: **${curr:,.0f}** ({mom:+.1f}% vs prior month).\n"
        )

    if analysis.results:
        lines.append("### Top Contributors\n")
        for row in analysis.results[:5]:
            name = row.get("ServiceName", row.get("MeterId", "Unknown"))
            sub = row.get("SubscriptionId", "")
            charges = row.get("TotalExternalCharges", 0)
            mom_row = row.get("MoMChangePct", 0)
            notes = row.get("Notes", "")
            lines.append(
                f"- **{name}** (`{sub}`)  \n"
                f"  ${charges:,.0f} | {mom_row:+.1f}% MoM  \n"
                f"  *{notes}*\n"
            )

    lines.append(f"\n> *Source: {analysis.source} | {analysis.notes}*")
    return "\n".join(lines)


def _synthesize_redis(question: str, analysis: AnalysisResponse) -> str:
    if analysis.status != "ok" or not analysis.results:
        return f"No cached data found. {analysis.notes}"

    lines = [f"## 🔴 Redis Cache Result — {analysis.timeWindow}\n"]
    for item in analysis.results:
        for k, v in item.items():
            lines.append(f"- **{k}**: {v}")
    lines.append(f"\n> *{analysis.notes}*")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# A2A client – calls Agent 2 using agent-framework-a2a
# ---------------------------------------------------------------------------

async def _call_agent2(req: AnalysisRequest, agent2_url: str) -> AnalysisResponse:
    async with A2AAgent(url=agent2_url) as agent:
        response = await agent.run(req.model_dump_json())
    return AnalysisResponse(**json.loads(response.text))


# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------

def build_agent_card(base_url: str) -> AgentCard:
    return AgentCard(
        name="BillingInsightOrchestrator",
        description=(
            "User-facing orchestrator agent for Azure billing insights. "
            "Understands natural language questions, delegates analytics to the "
            "Usage Analysis Agent via A2A, and synthesizes business-level explanations."
        ),
        version="1.0.0",
        url=base_url,
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        capabilities=AgentCapabilities(streaming=True),
        skills=[
            AgentSkill(
                id="billing_insight",
                name="Billing Insight",
                description=(
                    "Answer natural language questions about Azure cost spikes, "
                    "usage trends, and top contributors. Delegates data retrieval "
                    "and analysis to a specialist agent via A2A."
                ),
                tags=["billing", "orchestration", "azure", "insight", "a2a"],
                examples=[
                    "Why did Azure usage spike in November 2025?",
                    "What caused the cost increase in Nov 2025?",
                    "Show me the top contributors to the November billing spike",
                    "What does the Redis cache show for 2025-11?",
                ],
            ),
        ],
    )


def create_app() -> FastAPI:
    app = FastAPI(title="BillingInsightOrchestrator", version="1.0.0")

    host = os.getenv("ORCHESTRATOR_HOST", "127.0.0.1")
    port = os.getenv("ORCHESTRATOR_PORT", "9999")
    base_url = os.getenv("ORCHESTRATOR_BASE_URL", f"http://{host}:{port}")
    agent2_url = os.getenv("ANALYSIS_AGENT_BASE_URL", "http://127.0.0.1:9998")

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
        question = body["params"]["message"]["parts"][0]["text"]

        req = _build_analysis_request(question)
        try:
            analysis = await _call_agent2(req, agent2_url)
        except Exception as exc:
            answer = f"❌ Could not reach UsageAnalysisAgent: {exc}"
        else:
            if req.taskType.startswith("redis"):
                answer = _synthesize_redis(question, analysis)
            else:
                answer = _synthesize(question, analysis)

        msg = Message(
            role=Role.agent,
            parts=[Part(root=TextPart(text=answer))],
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
