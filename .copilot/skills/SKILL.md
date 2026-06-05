---
name: Agent2Agent Demo Application 
description: Create Demo Application for Agent to Agent Protocol in Microsoft Agent Framework
---


# Agent Skills – Agent2Agent (A2A) using agent-framework-a2a (Python)

This document defines the **skills** exposed by the A2A-enabled agents in this solution and standardizes Python A2A client integration on **`agent-framework-a2a`**.

Skills are published via **Agent Card** metadata and discovered/used by other agents through the A2A protocol.

## When to use this skill
Use this skill when the user needs to develop the Agent2Agent Demo application

## Overview

- **Protocol**: Agent2Agent (A2A)
- **Framework**: Microsoft Agent Framework
- **Python A2A Client**: `agent-framework-a2a`
- **Hosting Model**: A2A HTTP server (existing Starlette/Uvicorn app in this repo)
- **Card Discovery**: Use A2A card resolver against the agent endpoint
- **Interaction Modes**: non-streaming and streaming (SSE)

Install package:

```bash
pip install agent-framework-a2a --pre
```

Reference implementation:

- https://learn.microsoft.com/en-us/agent-framework/integrations/a2a?tabs=dotnet-cli%2Cuser-secrets&pivots=programming-language-python

Agents expose their capabilities declaratively through **Agent Skills**, which allow:

- Cross-agent discovery
- LLM-driven orchestration
- Secure, opaque inter-agent collaboration

---

# Skills.md – Agent2Agent Demo (Query → Analysis → Answer)

## Demo Overview
This demo showcases **Agent2Agent (A2A) communication** using the **Microsoft Agent Framework**, where two agents collaborate to answer a real enterprise-style question.

**Scenario**
> “Why did Azure usage spike in November 2025?”

The demo highlights **clear responsibility separation**, **structured delegation**, and **machine-to-machine agent calls**—not just two LLMs chatting.

---

## Agent Architecture

### Agent 1: Billing Insight Orchestrator (Planner / Synthesizer)
**Role**
- Primary user-facing agent
- Understands user intent
- Delegates analytical tasks to Agent 2
- Synthesizes and explains results

**Core Responsibilities**
- Parse natural language questions
- Decide *what analysis is required*
- Invoke Agent2Agent calls
- Convert structured results into business insights

**Key Skills**
- Agent orchestration
- Intent understanding
- Task decomposition
- Result synthesis
- Business-level explanation
- Error handling & fallback logic

**Technical Skills**
- Microsoft Agent Framework
- Agent2Agent (A2A) protocol
- `agent-framework-a2a` remote-agent client integration
- `A2AAgent` lifecycle (`async with ... as agent`)
- Agent card discovery via `A2ACardResolver`
- MCP client usage
- JSON-based task contracts
- Prompt engineering for delegation
- Markdown / response formatting

**Example Tasks**
- Identify required data dimensions (time, subscription, meter)
- Send analysis request to Agent 2
- Explain root cause of usage spike in plain language

---
## Agent 2 — Usage Analysis Agent (Executor / Specialist)

### Purpose
Non-user-facing specialist agent that performs deterministic data retrieval and analysis. It returns **structured, machine-readable results** (JSON/tables) back to Agent 1 for final synthesis.

### Core Capabilities
- Execute analytics queries against operational data sources (e.g., SQL/Kusto) and compute metrics (totals, deltas, MoM/YoY % change).
- Detect anomalies/spikes, identify top contributors, and produce auditable summaries.
- Return results using strict schemas (no narration unless requested).

### NEW: Redis Querying Capability (via MCP Server)
Agent 2 can query Redis-backed stores when Redis is used as:
- a **cache** for frequently accessed entities, or
- a **long-term memory store** for agent context/session persistence, or
- a **vector/search-enabled store** depending on the Redis setup. [1](https://microsoft.sharepoint.com/sites/presentations/_layouts/15/Doc.aspx?sourcedoc=%7B5F1E5578-4490-4BA4-B866-5EF578FD0AD2%7D&file=PREB10_Azure%20Managed%20Redis%20-%20PRE-DAY.pptx&action=edit&mobileredirect=true&DefaultItemOpen=1)

This is implemented by calling a **Redis MCP Server** that exposes Redis operations as agent-callable tools, enabling retrieval from Redis through tool invocation rather than free-form guessing. [1](https://microsoft.sharepoint.com/sites/presentations/_layouts/15/Doc.aspx?sourcedoc=%7B5F1E5578-4490-4BA4-B866-5EF578FD0AD2%7D&file=PREB10_Azure%20Managed%20Redis%20-%20PRE-DAY.pptx&action=edit&mobileredirect=true&DefaultItemOpen=1)

### Redis-Related Tasks (Examples)
- Pull cached results for a given analysis key (e.g., a precomputed monthly rollup).
- Retrieve session artifacts/state stored in Redis for continuity in multi-step workflows.
- Query Redis-based memory entries when Agent 1 asks for “what did we compute earlier?” or “fetch the last run result”. [1](https://microsoft.sharepoint.com/sites/presentations/_layouts/15/Doc.aspx?sourcedoc=%7B5F1E5578-4490-4BA4-B866-5EF578FD0AD2%7D&file=PREB10_Azure%20Managed%20Redis%20-%20PRE-DAY.pptx&action=edit&mobileredirect=true&DefaultItemOpen=1)

### Redis Tooling (Azure MCP Server)
When the environment is Azure-based, the agent can also use **Azure MCP Server Redis tools** to work with Azure Redis resources (e.g., inventory/list Redis resources, review configurations, and manage Redis deployments) via natural language tool calls. [2](https://learn.microsoft.com/en-us/azure/developer/azure-mcp-server/tools/azure-redis)[3](https://learn.microsoft.com/en-us/azure/developer/azure-mcp-server/services/azure-mcp-server-for-redis)

### Input Contract (Agent 1 → Agent 2)
Agent 1 sends a structured request specifying:
- `taskType`: `"usage_analysis" | "redis_fetch" | "redis_lookup" | "redis_inventory"`
- `timeWindow`: e.g., `"2025-11"`
- `dimensions`: e.g., `["SubscriptionId","MeterId"]`
- `metrics`: e.g., `["TotalQuantity","TotalExternalCharges"]`
- `redis`: `{ "keyPattern"?: "...", "lookupKey"?: "...", "namespace"?: "..." }`

### Output Contract (Agent 2 → Agent 1)
Agent 2 returns:
- `status`: `"ok" | "no_data" | "error"`
- `source`: `"sql" | "kusto" | "redis" | "azure_mcp_redis"`
- `results`: tables/arrays with metrics + contributors
- `notes`: short execution notes (e.g., which cache keys were used)

### Guardrails
- Always prefer tool-backed retrieval (SQL/Kusto/Redis MCP) over inference.
- Return concise, structured results; let Agent 1 handle narrative, explanation, and final response.

---

## Implementation Standard (Python A2A)

Use `agent-framework-a2a` for any Python code that connects to external A2A agents.

### Required Pattern for Agent 1 → Agent 2 calls

```python
import httpx
from a2a.client import A2ACardResolver
from agent_framework.a2a import A2AAgent

async def call_remote(a2a_host: str, prompt: str) -> str:
	async with httpx.AsyncClient(timeout=60.0) as http_client:
		resolver = A2ACardResolver(httpx_client=http_client, base_url=a2a_host)
		agent_card = await resolver.get_agent_card()

	async with A2AAgent(name=agent_card.name, agent_card=agent_card, url=a2a_host) as agent:
		response = await agent.run(prompt)
		return "\n".join(m.text for m in response.messages if getattr(m, "text", None))
```

### Streaming Pattern

```python
async with A2AAgent(name="remote", url="https://a2a-agent.example.com") as agent:
	async with agent.run("Tell me about yourself", stream=True) as stream:
		async for update in stream:
			for content in update.contents:
				if content.text:
					print(content.text, end="", flush=True)
```

### Long-Running Pattern

```python
async with A2AAgent(name="worker", url="https://a2a-agent.example.com") as agent:
	response = await agent.run("Process this large dataset", background=True)
	if response.continuation_token:
		result = await agent.poll_task(response.continuation_token)
```

### Endpoint/Protocol Notes

- Keep Agent Card metadata accurate (`name`, `description`, `version`, `url`, capabilities, skills).
- Prefer A2A protocol-compatible send/stream semantics for interoperability.
- Keep inter-agent payloads structured (Pydantic contracts), machine-readable, and auditable.