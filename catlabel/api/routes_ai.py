"""The assistant's settings, conversations and tools for the editor."""

import copy
import importlib.util
import json
import logging
from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from ..core import database
from ..core.models import (
    AIConfig,
    AIConversation,
    AIModelConfig,
    AIProvider,
    AITraceLog,
)
from ..core.threads import run_in_thread
from ..services.agent_context import build_agent_context
from ..services.ai_chat import ChatRequest, chat, check_environment_key
from ..services.ai_secrets import (
    known_environment_secrets,
    redact_secrets,
    sanitize_trace,
    secret_values,
)
from ..services.ai_tools import RECORDS_TOOL, design_of, execute_tool, tool_schemas
from ..services.prompts import build_system_prompt, describe_printer, describe_state
from .disconnect import run_until_disconnect

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] AI_AGENT: %(message)s"
)


router = APIRouter(prefix="/api/ai", tags=["AI Agent"])


def _active_model(session: Session) -> AIModelConfig | None:
    return (
        session.exec(
            select(AIModelConfig).where(col(AIModelConfig.is_active).is_(True))
        ).first()
        or session.exec(select(AIModelConfig)).first()
    )


@router.get("/runtime")
def ai_runtime_status() -> dict[str, Any]:
    """Say what is missing before the first message, not after it."""
    with Session(database.engine) as session:
        model = _active_model(session)
    return {
        "available": importlib.util.find_spec("litellm") is not None,
        "model": model.name or model.model_name if model else None,
    }


class ManualPromptRequest(BaseModel):
    intent: str
    canvas_state: dict[str, Any]
    printer_info: dict[str, Any] | None = None


class ManualExecuteRequest(BaseModel):
    tool_calls: list[dict[str, Any]]
    canvas_state: dict[str, Any]


class ModelDTO(BaseModel):
    id: int | str | None = None
    name: str
    model_name: str
    vision_capable: bool
    reasoning_effort: str
    is_active: bool


class ProviderDTO(BaseModel):
    id: int | str | None = None
    name: str
    provider: str
    api_key: str | None = None
    clear_api_key: bool = False
    base_url: str
    use_env: bool
    vertex_region: str
    models: list[ModelDTO] = Field(default_factory=list)


def _saved_secrets(session: Session) -> tuple[str, ...]:
    values = [provider.api_key for provider in session.exec(select(AIProvider)).all()]
    values.extend(config.api_key for config in session.exec(select(AIConfig)).all())
    return secret_values(values) + known_environment_secrets()


def _redact_stored_observability(session: Session, secrets: Iterable[str]) -> None:
    """Scrub retained observations before retiring credentials, in their transaction."""
    for conversation in session.exec(select(AIConversation)).all():
        conversation.title = redact_secrets(conversation.title, secrets)
        conversation.messages_json = redact_secrets(
            conversation.messages_json, secrets, redact_fields=False
        )
        session.add(conversation)
    for trace in session.exec(select(AITraceLog)).all():
        trace.model_used = redact_secrets(trace.model_used, secrets)
        trace.request_messages_json = redact_secrets(
            trace.request_messages_json, secrets
        )
        trace.response_message_json = redact_secrets(
            trace.response_message_json, secrets
        )
        session.add(trace)


def _copy_legacy_provider(session: Session) -> None:
    """Turn the single configuration of early versions into a provider, and keep it."""
    old = session.get(AIConfig, 1)
    if old is None or session.exec(select(AIProvider)).first():
        return
    provider = AIProvider(
        name="Default Provider",
        provider=old.provider,
        api_key=old.api_key,
        base_url=old.base_url,
        use_env=old.use_env,
        vertex_region=old.vertex_region,
    )
    session.add(provider)
    session.flush()
    assert provider.id is not None
    model_name = old.model_name or "gpt-4o"
    session.add(
        AIModelConfig(
            provider_id=provider.id,
            name=model_name.split("/")[-1],
            model_name=model_name,
            vision_capable=True,
            is_active=True,
        )
    )


def _plain_custom_model_names(session: Session) -> None:
    """Custom providers up to 0.3.2 only worked if openai/ was typed before the name."""
    models = session.exec(
        select(AIModelConfig)
        .join(AIProvider, col(AIProvider.id) == col(AIModelConfig.provider_id))
        .where(AIProvider.provider == "custom")
    ).all()
    for model in models:
        model.model_name = model.model_name.removeprefix("openai/")
        session.add(model)


_MIGRATIONS: dict[str, Callable[[Session], None]] = {
    "ai_providers_v1": _copy_legacy_provider,
    "ai_custom_model_names_v1": _plain_custom_model_names,
}


def migrate_ai_settings(engine: Engine) -> None:
    """Bring the settings of earlier versions up to date, each step once or not at all."""
    for name, migrate in _MIGRATIONS.items():
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE IF NOT EXISTS catlabel_migrations (name TEXT PRIMARY KEY)"
            )
            if connection.exec_driver_sql(
                "SELECT name FROM catlabel_migrations WHERE name = ?", (name,)
            ).first():
                continue
            with Session(bind=connection) as session:
                migrate(session)
                session.flush()
                connection.exec_driver_sql(
                    "INSERT INTO catlabel_migrations (name) VALUES (?)", (name,)
                )


def _normalize_manual_tool_call(call: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    if not isinstance(call, dict):
        raise ValueError("Each tool call must be an object.")

    function = call.get("function") or {}
    tool_name = (
        call.get("tool")
        or call.get("name")
        or call.get("tool_name")
        or function.get("name")
    )
    arguments = call.get("arguments", call.get("args"))

    if arguments is None and function:
        arguments = function.get("arguments", {})

    if arguments is None:
        arguments = {}

    if isinstance(arguments, str):
        arguments = json.loads(arguments or "{}")

    if not isinstance(arguments, dict):
        raise ValueError("Tool call arguments must be an object.")

    if not tool_name:
        raise ValueError("Tool call is missing a tool name.")

    return str(tool_name), arguments


@router.get("/config")
def get_providers():
    with Session(database.engine) as session:
        providers = session.exec(select(AIProvider)).all()
        result = []
        for provider in providers:
            models = session.exec(
                select(AIModelConfig).where(AIModelConfig.provider_id == provider.id)
            ).all()
            provider_dict = (
                provider.model_dump()
                if hasattr(provider, "model_dump")
                else provider.dict()
            )
            provider_dict.pop("api_key", None)
            provider_dict["has_api_key"] = bool(provider.api_key)
            provider_dict["models"] = [
                model.model_dump() if hasattr(model, "model_dump") else model.dict()
                for model in models
            ]
            result.append(provider_dict)
        return result


def _check_address(payload: ProviderDTO, saved: AIProvider | None) -> None:
    """Never send a key or a label to another server than the one on the screen."""
    name = payload.name or "the provider"
    if payload.provider == "custom" and not payload.base_url.startswith(
        ("http://", "https://")
    ):
        raise HTTPException(
            status_code=400,
            detail=f"Enter the base URL of {name}. It starts with http:// or https://.",
        )
    if payload.use_env:
        try:
            check_environment_key(payload.name, payload.base_url)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
    if saved is None or not saved.api_key or payload.api_key or payload.clear_api_key:
        return
    if (payload.provider, payload.base_url) != (saved.provider, saved.base_url):
        raise HTTPException(
            status_code=400,
            detail=f"The type or base URL of {name} has changed. Enter its key again, or remove the saved one.",
        )


@router.post("/config")
def save_provider(payload: ProviderDTO):
    if payload.clear_api_key and payload.api_key:
        raise HTTPException(
            status_code=400, detail="Cannot replace and clear an API key together."
        )
    payload.base_url = payload.base_url.strip()
    with Session(database.engine) as session:
        provider = (
            session.get(AIProvider, payload.id) if isinstance(payload.id, int) else None
        )
        if isinstance(payload.id, int) and provider is None:
            raise HTTPException(status_code=404, detail="AI provider not found.")
        _check_address(payload, provider)
        if provider is not None and (
            payload.clear_api_key
            or (payload.api_key and payload.api_key != provider.api_key)
        ):
            _redact_stored_observability(session, _saved_secrets(session))
        if any(model.is_active for model in payload.models):
            for model in session.exec(select(AIModelConfig)).all():
                model.is_active = False
                session.add(model)

        provider = provider or AIProvider()
        provider.sqlmodel_update(
            payload.model_dump(exclude={"id", "models", "api_key", "clear_api_key"})
        )
        if payload.clear_api_key:
            provider.api_key = ""
        elif payload.api_key:
            provider.api_key = payload.api_key
        session.add(provider)
        session.flush()
        assert provider.id is not None

        saved_models = {
            model.id: model
            for model in session.exec(
                select(AIModelConfig).where(AIModelConfig.provider_id == provider.id)
            ).all()
        }
        for given in payload.models:
            model = (
                saved_models.pop(given.id, None) if isinstance(given.id, int) else None
            )
            model = model or AIModelConfig(provider_id=provider.id)
            model.sqlmodel_update(given.model_dump(exclude={"id"}))
            session.add(model)
        for model in saved_models.values():
            session.delete(model)
        session.commit()
        return {"status": "ok", "id": provider.id}


@router.delete("/config/{provider_id}")
def delete_provider(provider_id: int):
    with Session(database.engine) as session:
        provider = session.get(AIProvider, provider_id)
        if provider:
            _redact_stored_observability(session, _saved_secrets(session))
            models = session.exec(
                select(AIModelConfig).where(AIModelConfig.provider_id == provider.id)
            ).all()
            for model in models:
                session.delete(model)
            session.delete(provider)
            session.commit()
        return {"status": "ok"}


@router.get("/history")
def get_histories():
    with Session(database.engine) as session:
        convos = session.exec(
            select(AIConversation).order_by(col(AIConversation.updated_at).desc())
        ).all()
        return redact_secrets(
            [
                {"id": c.id, "title": c.title, "updated_at": c.updated_at}
                for c in convos
            ],
            _saved_secrets(session),
        )


@router.get("/history/{conv_id}")
def get_history(conv_id: int):
    with Session(database.engine) as session:
        c = session.get(AIConversation, conv_id)
        if not c:
            raise HTTPException(status_code=404)
        return redact_secrets(
            {"id": c.id, "title": c.title, "messages": json.loads(c.messages_json)},
            _saved_secrets(session),
            redact_fields=False,
        )


@router.get("/history/{conv_id}/trace")
def get_history_trace(conv_id: int):
    with Session(database.engine) as session:
        traces = session.exec(
            select(AITraceLog)
            .where(AITraceLog.conversation_id == conv_id)
            .order_by(col(AITraceLog.id).asc())
        ).all()
        return sanitize_trace(
            [
                {
                    "id": t.id,
                    "timestamp": t.timestamp.isoformat(),
                    "model_used": t.model_used,
                    "prompt_tokens": t.prompt_tokens,
                    "completion_tokens": t.completion_tokens,
                    "cost": t.cost,
                    "request_messages": json.loads(t.request_messages_json),
                    "response_message": json.loads(t.response_message_json),
                }
                for t in traces
            ],
            _saved_secrets(session),
        )


@router.post("/history")
def create_history(data: dict):
    with Session(database.engine) as session:
        title = data.get("title", "New Conversation")
        messages = data.get("messages", [])
        c = AIConversation(title=title, messages_json=json.dumps(messages))
        session.add(c)
        session.commit()
        session.refresh(c)
        return {"id": c.id}


@router.put("/history/{conv_id}")
def update_history(conv_id: int, data: dict):
    with Session(database.engine) as session:
        c = session.get(AIConversation, conv_id)
        if not c:
            raise HTTPException(status_code=404)
        if "title" in data:
            c.title = data["title"]
        if "messages" in data:
            c.messages_json = json.dumps(data["messages"])
        c.updated_at = datetime.utcnow()
        session.add(c)
        session.commit()
        return {"status": "ok"}


@router.delete("/history/{conv_id}")
def delete_history(conv_id: int):
    with Session(database.engine) as session:
        c = session.get(AIConversation, conv_id)
        if c:
            session.delete(c)

            traces = session.exec(
                select(AITraceLog).where(AITraceLog.conversation_id == conv_id)
            ).all()
            for t in traces:
                session.delete(t)

            session.commit()
        return {"status": "ok"}


_EXTERNAL_PROMPT = """{rules}

TOOLS
{tools}

USER REQUEST
{intent}

{state}

ANSWER
The user may add a picture of the label to this chat. Then it shows overlaps, spacing and alignment better than the numbers do.
Answer with tool calls only, in one Markdown code block, without a word outside it:
```json
[{{"tool": "apply_preset", "arguments": {{"preset_name": "…"}}}}]
```"""


@router.post("/manual/prompt-builder")
def build_manual_prompt(req: ManualPromptRequest):
    """Put rules, tools and the design into one prompt for any chat service."""
    context = build_agent_context(database.engine)
    return {
        "prompt": _EXTERNAL_PROMPT.format(
            rules=build_system_prompt(
                context, describe_printer(req.printer_info, context)
            ),
            tools="\n".join(
                json.dumps(tool["function"], ensure_ascii=False, separators=(",", ":"))
                for tool in tool_schemas(can_see=False)
                if tool["function"]["name"] != RECORDS_TOOL  # All are in the prompt.
            ),
            intent=req.intent.strip(),
            state=describe_state(
                design_of(req.canvas_state),
                req.canvas_state.get("__project_id__"),
                all_records=True,
            ),
        )
    }


@router.post("/manual/execute")
def execute_manual_tools(req: ManualExecuteRequest):
    """Execute an array of tool calls against the provided canvas state."""
    canvas_state_copy = copy.deepcopy(req.canvas_state)
    results = []

    for index, call in enumerate(req.tool_calls):
        try:
            tool_name, arguments = _normalize_manual_tool_call(call)
            result = execute_tool(tool_name, arguments, canvas_state_copy)
            status = "success"
            if isinstance(result, str):
                if result.startswith("Error:"):
                    status = "error"
                elif result.startswith("Confirmation required:"):
                    status = "confirmation_required"
            results.append(
                {
                    "index": index,
                    "tool": tool_name,
                    "status": status,
                    "result": result,
                }
            )
        except Exception as e:
            results.append(
                {
                    "index": index,
                    "tool": call.get("tool") or call.get("name") or "unknown",
                    "status": "error",
                    "result": str(e),
                }
            )

    return {"canvas_state": canvas_state_copy, "execution_results": results}


def _active_ai() -> tuple[AIProvider, AIModelConfig, tuple[str, ...]]:
    with Session(database.engine) as session:
        model = _active_model(session)
        if model is None:
            raise HTTPException(
                status_code=400,
                detail="No AI model is set up. Add a provider and a model in AI settings.",
            )
        provider = session.get(AIProvider, model.provider_id)
        if provider is None:
            raise HTTPException(
                status_code=400,
                detail="The provider of the chosen AI model is gone. Choose another in AI settings.",
            )
        return provider, model, _saved_secrets(session)


@router.post("/chat")
async def chat_with_agent(req: ChatRequest, request: Request) -> dict[str, Any]:
    """Answer a message. Cancelling in the editor also stops the model."""
    provider, model, secrets = await run_in_thread(_active_ai)
    return await run_until_disconnect(request, chat(req, provider, model, secrets))
