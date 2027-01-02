"""One turn of the built-in assistant: ask the model, run its tools, and repeat."""

from __future__ import annotations

import asyncio
import copy
import importlib
import json
import logging
from contextlib import suppress
from functools import partial
from ipaddress import ip_address
from types import ModuleType
from typing import Any, cast
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import delete
from sqlmodel import Session, col, select

from ..core import database
from ..core.models import AIModelConfig, AIProvider, AITraceLog
from ..core.threads import run_in_thread
from .agent_context import build_agent_context
from .ai_secrets import redact_secrets, sanitize_trace
from .ai_tools import PREVIEW_TOOL, design_of, execute_tool, tool_schemas
from .prompts import build_system_prompt, describe_printer, describe_state

JsonObject = dict[str, Any]
logger = logging.getLogger(__name__)

MAX_ROUNDS = 20
# The editor waits a little longer, so that it gets what was done by then.
TURN_SECONDS = 300
MAX_TRACES = 200

_LAST_ROUND = (
    "You have used all rounds of this turn and cannot call tools any more. Say what you "
    "did and what is left, and ask the user whether to go on."
)


class ChatRequest(BaseModel):
    messages: list[JsonObject]
    canvas_state: JsonObject
    printer_info: JsonObject | None = None
    current_canvas_b64: str | None = None
    conv_id: int | None = None


def load_ai_sdk() -> ModuleType:
    try:
        return importlib.import_module("litellm")
    except ImportError as error:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "ai_addon_required",
                "message": "Cloud chat needs the AI add-on. Close CatLabel and run the launcher with --install-ai. If it is already installed, use --repair.",
            },
        ) from error


def _check_vertex_credentials(api_key: str) -> None:
    try:
        credentials = json.loads(api_key)
    except ValueError as error:
        raise ValueError("Vertex credentials must be valid JSON") from error
    if not isinstance(credentials, dict):
        raise ValueError("Vertex credentials must be a JSON object")
    fields = cast(JsonObject, credentials)
    needs_key = fields.get("type") not in ("external_account", "authorized_user")
    if ("private_key" in fields or needs_key) and not isinstance(
        fields.get("private_key"), str
    ):
        raise ValueError("Vertex credentials must contain a string private_key")


def check_environment_key(name: str, address: str) -> None:
    """Refuse to send a key from the environment where others could read it."""
    url = urlsplit(address)
    host = url.hostname or ""
    with suppress(ValueError):
        if ip_address(host).is_loopback:
            return
    if url.scheme == "http" and host != "localhost":
        raise ValueError(
            f"The key from the environment would travel to {name or 'this server'} "
            "unprotected. Use an address with https://, or switch the environment "
            "variables off for it in AI settings."
        )


def provider_options(provider: AIProvider, model: AIModelConfig) -> JsonObject:
    """Translate the saved settings for LiteLLM."""
    options: JsonObject = {"model": f"{provider.provider}/{model.model_name}"}
    if provider.provider == "custom":
        # The name goes to the server as it is: LiteLLM only takes this prefix off.
        options["model"] = f"openai/{model.model_name}"
        if not provider.base_url:
            raise ValueError(f"Enter the base URL of {provider.name} in AI settings.")
    if provider.base_url:
        options["api_base"] = provider.base_url
    if model.reasoning_effort:
        options["reasoning_effort"] = model.reasoning_effort
        if provider.provider == "custom":
            options["allowed_openai_params"] = ["reasoning_effort"]
    if provider.provider == "vertex_ai" and provider.vertex_region:
        options["vertex_location"] = provider.vertex_region
    if provider.use_env:
        check_environment_key(provider.name, provider.base_url)
        return options
    if provider.provider == "vertex_ai":
        # Both Gemini and legacy Vertex accept inline JSON, so no file is needed.
        _check_vertex_credentials(provider.api_key)
        options["vertex_credentials"] = provider.api_key
    elif provider.provider == "custom":
        # Without a key, LiteLLM would send the one for OpenAI from the environment.
        options["api_key"] = provider.api_key or "not-needed"
    else:
        options["api_key"] = provider.api_key
    return options


def _as_dict(value: object) -> JsonObject:
    if isinstance(value, dict):
        return cast(JsonObject, value)
    return cast(Any, value).model_dump(exclude_none=True)


def _message(reply: object) -> JsonObject:
    fields = ("role", "content", "name", "tool_calls", "tool_call_id")
    given = _as_dict(reply)
    message = {key: given[key] for key in fields if key in given}
    if message.get("role") == "assistant":
        message.setdefault("content", None)
    return message


def _add_design(message: JsonObject, request: ChatRequest, *, can_see: bool) -> None:
    """Show the model the design that the user's last message is about."""
    text = message.get("content")
    if message.get("role") != "user" or not isinstance(text, str):
        return
    project_id = request.canvas_state.get("__project_id__")
    state = describe_state(design_of(request.canvas_state), project_id)
    message["content"] = f"{text}\n\n{state}"
    if can_see and request.current_canvas_b64:
        url = f"data:image/png;base64,{request.current_canvas_b64}"
        message["content"] = [
            {"type": "text", "text": message["content"]},
            {"type": "image_url", "image_url": {"url": url}},
        ]


class _Turn:
    """The messages of a turn, the design as far as it got, and what it cost."""

    def __init__(
        self, request: ChatRequest, model: AIModelConfig, secrets: tuple[str, ...]
    ) -> None:
        self.request = request
        self.secrets = secrets
        self.can_see = model.vision_capable
        self.canvas = copy.deepcopy(request.canvas_state)
        self.messages: list[JsonObject] = []
        self.new_messages: list[JsonObject] = []
        self.usage: JsonObject = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cost": 0.0,
            "model_used": model.model_name,
        }
        self._logged = 0

    def prepare(self) -> None:
        context = build_agent_context(database.engine)
        printer = describe_printer(self.request.printer_info, context)
        system = {"role": "system", "content": build_system_prompt(context, printer)}
        self.messages = redact_secrets(
            [system, *self.request.messages], self.secrets, redact_fields=False
        )
        _add_design(self.messages[-1], self.request, can_see=self.can_see)
        with Session(database.engine) as session:
            known = session.exec(
                select(AITraceLog.id).where(
                    AITraceLog.conversation_id == self.request.conv_id
                )
            ).first()
        if known is not None:  # The log has the earlier messages already.
            self._logged = len(self.messages) - 1

    async def run(self, sdk: ModuleType, options: JsonObject) -> None:
        deadline = asyncio.get_running_loop().time() + TURN_SECONDS
        for round_number in range(1, MAX_ROUNDS + 1):
            tools: JsonObject = {
                "tools": tool_schemas(can_see=self.can_see),
                "tool_choice": "auto",
            }
            if round_number == MAX_ROUNDS:
                self.messages.append({"role": "system", "content": _LAST_ROUND})
                tools = {}
            try:
                async with asyncio.timeout_at(deadline):
                    response = await sdk.acompletion(
                        messages=self.messages,
                        timeout=TURN_SECONDS,
                        **options,
                        **tools,
                    )
            except TimeoutError as error:
                raise TimeoutError(
                    f"The model took longer than {TURN_SECONDS // 60} minutes."
                ) from error
            reply = redact_secrets(
                _message(response.choices[0].message), self.secrets, redact_fields=False
            )
            await run_in_thread(partial(self._record, sdk, response, reply))
            self._add(reply)
            calls = [_as_dict(call) for call in reply.get("tool_calls") or []]
            for call in calls:
                self._add(await run_in_thread(partial(self._call_tool, call)))
            if not calls or self._wants_preview():
                return

    def _add(self, message: JsonObject) -> None:
        self.messages.append(message)
        self.new_messages.append(message)

    def _wants_preview(self) -> bool:
        actions = self.canvas.get("__actions__", [])
        return any(a["action"] == "frontend_visual_preview" for a in actions)

    def _call_tool(self, call: JsonObject) -> JsonObject:
        function = _as_dict(call["function"])
        name = str(function.get("name"))
        try:
            if name == PREVIEW_TOOL and not self.can_see:
                raise ValueError("This model cannot see pictures.")
            arguments = json.loads(function.get("arguments") or "{}")
            if not isinstance(arguments, dict):
                raise ValueError("The arguments must be an object.")
            result = execute_tool(name, cast(JsonObject, arguments), self.canvas)
        except Exception as error:
            result = f"Error: {error}"
        result = redact_secrets(result, self.secrets, redact_fields=False)
        logger.info("%s: %.200s", redact_secrets(name, self.secrets), result)
        return {
            "role": "tool",
            "name": name,
            "tool_call_id": call.get("id"),
            "content": result,
        }

    def _record(self, sdk: ModuleType, response: Any, reply: JsonObject) -> None:
        """Add up what the call cost, and log what was new in it."""
        usage = getattr(response, "usage", None)
        tokens = _as_dict(usage) if usage else {}
        prompt = int(tokens.get("prompt_tokens") or 0)
        completion = int(tokens.get("completion_tokens") or 0)
        try:
            cost = float(sdk.completion_cost(completion_response=response) or 0.0)
        except Exception:  # LiteLLM has no price for every model.
            cost = 0.0
        used = str(getattr(response, "model", "") or self.usage["model_used"])
        self.usage["prompt_tokens"] += prompt
        self.usage["completion_tokens"] += completion
        self.usage["cost"] += cost
        self.usage["model_used"] = used
        conversation = self.request.conv_id
        if conversation is None:
            return
        sent = sanitize_trace(self.messages[self._logged :], self.secrets)
        self._logged = len(self.messages) + 1  # The reply is logged beside them.
        with Session(database.engine) as session:
            session.add(
                AITraceLog(
                    conversation_id=conversation,
                    model_used=redact_secrets(used, self.secrets),
                    prompt_tokens=prompt,
                    completion_tokens=completion,
                    cost=cost,
                    request_messages_json=json.dumps(sent),
                    response_message_json=json.dumps(
                        sanitize_trace(reply, self.secrets)
                    ),
                )
            )
            session.flush()
            surplus = session.exec(
                select(AITraceLog.id)
                .where(AITraceLog.conversation_id == conversation)
                .order_by(col(AITraceLog.id).desc())
                .offset(MAX_TRACES)
            ).all()
            session.execute(delete(AITraceLog).where(col(AITraceLog.id).in_(surplus)))
            session.commit()


async def chat(
    request: ChatRequest,
    provider: AIProvider,
    model: AIModelConfig,
    secrets: tuple[str, ...],
) -> JsonObject:
    """Answer the user's last message. After an error, what was done by then counts."""
    sdk = await run_in_thread(load_ai_sdk)
    turn = _Turn(request, model, secrets)
    failure: JsonObject = {}
    logger.info("Asking %s", redact_secrets(model.model_name, secrets))
    try:
        await run_in_thread(turn.prepare)
        await turn.run(sdk, provider_options(provider, model))
    except Exception as error:
        reason = redact_secrets(str(error), secrets)[:500] or type(error).__name__
        failure = {"error": reason, "error_id": uuid4().hex}
        logger.error("AI chat failed [%s]: %s", failure["error_id"], reason)
    tokens = turn.usage["prompt_tokens"] + turn.usage["completion_tokens"]
    return {
        **failure,
        "new_messages": turn.new_messages,
        "canvas_state": turn.canvas,
        "usage": {**redact_secrets(turn.usage, secrets), "total_tokens": tokens},
    }
