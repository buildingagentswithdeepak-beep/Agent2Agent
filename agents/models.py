from __future__ import annotations

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Billing A2A Contract Models
# ---------------------------------------------------------------------------

class RedisQueryParams(BaseModel):
    """Parameters for Redis-backed retrieval tasks."""
    keyPattern: str | None = None
    lookupKey: str | None = None
    namespace: str | None = None


class AnalysisRequest(BaseModel):
    """Structured request from Agent 1 → Agent 2."""
    taskType: str  # "usage_analysis" | "redis_fetch" | "redis_lookup" | "redis_inventory"
    timeWindow: str  # e.g. "2025-11"
    dimensions: list[str] = Field(default_factory=list)  # e.g. ["SubscriptionId", "MeterId"]
    metrics: list[str] = Field(default_factory=list)     # e.g. ["TotalQuantity", "TotalExternalCharges"]
    redis: RedisQueryParams | None = None


class AnalysisResponse(BaseModel):
    """Structured response from Agent 2 → Agent 1."""
    status: str  # "ok" | "no_data" | "error"
    source: str  # "sql" | "kusto" | "redis" | "mock"
    timeWindow: str
    results: list[dict] = Field(default_factory=list)
    summary: dict = Field(default_factory=dict)
    notes: str = ""
