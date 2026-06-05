"""
Billing Demo Client
-------------------
Demonstrates the full Agent2Agent billing insight scenario:
  1. Discover Agent 1 (BillingInsightOrchestrator) via agent-card
  2. Ask a natural language billing question (non-streaming)
  3. Ask the same question with streaming
  4. Ask a Redis-backed cache question

Run (with both agents already started):
    python -m agents.billing_demo_client
"""
from __future__ import annotations

import asyncio
import os

import httpx

from a2a.client.card_resolver import A2ACardResolver
from agent_framework_a2a import A2AAgent

ORCHESTRATOR_URL = os.getenv("ORCHESTRATOR_BASE_URL", "http://127.0.0.1:9999")
ANALYSIS_AGENT_URL = os.getenv("ANALYSIS_AGENT_BASE_URL", "http://127.0.0.1:9998")

DEMO_QUESTION = "Why did Azure usage spike in November 2025?"


async def discover_agent(base_url: str, label: str) -> None:
    async with httpx.AsyncClient(timeout=10.0) as http_client:
        resolver = A2ACardResolver(http_client, base_url)
        card = await resolver.get_agent_card()
    print(f"\n{'='*60}")
    print(f"Discovered {label}: {card.name}  v{card.version}")
    print(f"URL : {card.url}")
    print(f"Skills: {[s.id for s in (card.skills or [])]}")


async def ask_non_streaming(question: str) -> None:
    print(f"\n{'='*60}")
    print(f"[NON-STREAMING]  {question}")
    print("="*60)
    async with A2AAgent(url=ORCHESTRATOR_URL) as agent:
        response = await agent.run(question)
    print(response.text)


async def ask_streaming(question: str) -> None:
    print(f"\n{'='*60}")
    print(f"[STREAMING]  {question}")
    print("="*60)
    async with httpx.AsyncClient(timeout=10.0) as http_client:
        resolver = A2ACardResolver(http_client, ORCHESTRATOR_URL)
        card = await resolver.get_agent_card()
    async with A2AAgent(agent_card=card) as agent:
        async for update in agent.run(question, stream=True):
            print(update.text)


async def ask_redis_question() -> None:
    question = "What does the Redis cache show for billing in November 2025?"
    print(f"\n{'='*60}")
    print(f"[REDIS FETCH — NON-STREAMING]  {question}")
    print("="*60)
    async with A2AAgent(url=ORCHESTRATOR_URL) as agent:
        response = await agent.run(question)
    print(response.text)


async def main() -> None:
    print("\n🚀 Agent2Agent — Billing Insight Demo")
    print("   Scenario: 'Why did Azure usage spike in November 2025?'")

    await discover_agent(ORCHESTRATOR_URL, "Agent 1")
    await discover_agent(ANALYSIS_AGENT_URL, "Agent 2")

    await ask_non_streaming(DEMO_QUESTION)
    await ask_streaming(DEMO_QUESTION)
    await ask_redis_question()


if __name__ == "__main__":
    asyncio.run(main())
