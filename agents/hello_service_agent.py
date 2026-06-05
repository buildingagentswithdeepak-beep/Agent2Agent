from __future__ import annotations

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


def build_agent_card(base_url: str) -> AgentCard:
    return AgentCard(
        name="HelloServiceAgent",
        description="A sample A2A-hosted agent that returns a greeting message.",
        version="1.0.0",
        url=base_url,
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        capabilities=AgentCapabilities(streaming=True),
        skills=[
            AgentSkill(
                id="hello_service",
                name="Hello Service",
                description="Returns a greeting message from Agent A.",
                tags=["hello", "demo", "a2a"],
                examples=["hello", "call hello service"],
            )
        ],
    )


def make_greeting(user_text: str) -> str:
    text = user_text.strip() if user_text else ""
    if not text:
        return "Hello from HelloServiceAgent."
    return f"Hello from HelloServiceAgent. You said: {text}"


def create_app() -> FastAPI:
    app = FastAPI(title="HelloServiceAgent", version="1.0.0")
    host = os.getenv("HELLO_AGENT_HOST", "127.0.0.1")
    port = os.getenv("HELLO_AGENT_PORT", "9999")
    base_url = os.getenv("HELLO_AGENT_BASE_URL", f"http://{host}:{port}")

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
        user_text = body["params"]["message"]["parts"][0]["text"]
        reply = make_greeting(user_text)

        msg = Message(
            role=Role.agent,
            parts=[Part(root=TextPart(text=reply))],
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
