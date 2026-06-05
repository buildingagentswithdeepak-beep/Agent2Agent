from __future__ import annotations

import argparse
import asyncio
import os

import httpx

from a2a.client.card_resolver import A2ACardResolver
from agent_framework_a2a import A2AAgent


async def run_demo(prompt: str) -> None:
    remote_base_url = os.getenv("HELLO_AGENT_BASE_URL", "http://127.0.0.1:9999")

    # Discover agent card
    async with httpx.AsyncClient(timeout=10.0) as http_client:
        resolver = A2ACardResolver(http_client, remote_base_url)
        card = await resolver.get_agent_card()

    print(f"Discovered Agent: {card.name} @ {card.url}")
    print(f"Skills: {[skill.id for skill in (card.skills or [])]}")

    # Non-streaming call
    async with A2AAgent(url=remote_base_url) as agent:
        response = await agent.run(prompt)
    print(f"\nNon-streaming reply:\n{response.text}")

    # Streaming call
    async with A2AAgent(agent_card=card) as agent:
        chunks: list[str] = []
        async with agent.run(prompt, stream=True) as stream:
            async for update in stream:
                chunks.append(update.text)
    print(f"\nStreaming reply:\n{''.join(chunks)}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Coordinator agent that calls a remote A2A agent")
    parser.add_argument("--prompt", default="hello", help="Prompt to send to Agent A")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    asyncio.run(run_demo(args.prompt))
