"""The assistant sees the design, edits it by the rules of every editor, and stops in time."""

from __future__ import annotations

import asyncio
import json
import os
import stat
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import patch

import litellm
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from catlabel.api import routes_ai
from catlabel.core import database
from catlabel.core.models import (
    AIConversation,
    AIModelConfig,
    AIProvider,
    AITraceLog,
    LabelPreset,
)
from catlabel.services import ai_chat, projects
from catlabel.services.ai_secrets import redact_secrets
from catlabel.services.ai_tools import execute_tool, tool_schemas
from catlabel.services.documents import create_document

JsonObject = dict[str, Any]
PHOTO = "data:image/png;base64," + "A" * 5000


def design(*elements: JsonObject, **fields: Any) -> JsonObject:
    return {**create_document(48, 25), "items": list(elements), **fields}


def text(element_id: str, value: str, **fields: Any) -> JsonObject:
    place = {"x": 0, "y": 0, "width": 200, "height": 40, "pageIndex": 0}
    return {"id": element_id, "type": "text", "text": value, **place, **fields}


def call(tool: str, /, **arguments: Any) -> JsonObject:
    function = {"name": tool, "arguments": json.dumps(arguments)}
    return {"id": f"call-{tool}", "type": "function", "function": function}


def edit(*operations: JsonObject) -> JsonObject:
    return call("edit_design", operations=list(operations))


def reply(content: str | None = None, *calls: JsonObject) -> SimpleNamespace:
    message = {"role": "assistant", "content": content}
    if calls:
        message["tool_calls"] = list(calls)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message)],
        usage={"prompt_tokens": 100, "completion_tokens": 10},
        model="test-model",
    )


class AssistantTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        self.addCleanup(self.engine.dispose)
        SQLModel.metadata.create_all(self.engine)
        engine_patch = patch.object(database, "engine", self.engine)
        engine_patch.start()
        self.addCleanup(engine_patch.stop)
        app = FastAPI()
        app.include_router(routes_ai.router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.sent: list[JsonObject] = []

    def choose_model(self, **settings: Any) -> None:
        provider = AIProvider(api_key=settings.pop("api_key", "k" * 20))
        with Session(self.engine) as session:
            session.add(provider)
            session.flush()
            assert provider.id is not None
            model = AIModelConfig(
                provider_id=provider.id, model_name="test-model", is_active=True
            )
            session.add(model.sqlmodel_update(settings))
            session.commit()

    def chat(
        self, canvas: JsonObject, *replies: object, message: str = "Go on", **more: Any
    ) -> JsonObject:
        """Answer each request with the next reply, or raise it."""
        answers = iter(replies)

        async def complete(**kwargs: Any) -> object:
            self.sent.append(json.loads(json.dumps(kwargs)))
            answer = next(answers)
            if isinstance(answer, Exception):
                raise answer
            return answer

        body = {
            "messages": [{"role": "user", "content": message}],
            "canvas_state": canvas,
            **more,
        }
        with (
            patch.object(litellm, "acompletion", complete),
            patch.object(litellm, "completion_cost", return_value=0.5),
        ):
            response = self.client.post("/api/ai/chat", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()


class ConversationTests(AssistantTestCase):
    def test_it_sees_the_design_and_changes_what_is_there(self) -> None:
        self.choose_model()
        canvas = design(
            text("title", "Strawberry"),
            text("old", "2025"),
            {"id": "photo", "type": "image", "src": PHOTO, "pageIndex": 0},
            __project_id__=7,
            __project_revision__=2,
        )
        result = self.chat(
            canvas,
            reply(
                None,
                edit(
                    {"op": "update_element", "id": "title", "patch": {"text": "Plum"}},
                    {"op": "remove_element", "id": "old"},
                ),
            ),
            reply("Done."),
            message="Make it plum",
        )
        question = self.sent[0]["messages"][-1]["content"]
        self.assertTrue(question.startswith("Make it plum\n"), question[:80])
        self.assertIn("Open project: ID 7.", question)
        self.assertIn('"text":"Strawberry"', question)
        self.assertIn("catlabel://embedded/", question)
        self.assertNotIn("A" * 300, question)
        items = {item["id"]: item for item in result["canvas_state"]["items"]}
        self.assertEqual(set(items), {"title", "photo"})
        self.assertEqual(items["title"]["text"], "Plum")
        self.assertEqual(items["photo"]["src"], PHOTO)
        self.assertEqual(result["canvas_state"]["__project_id__"], 7)
        # The conversation keeps the words, and the next message brings the next design.
        self.assertNotIn("Strawberry", json.dumps(result["new_messages"]))
        self.assertEqual(result["usage"]["total_tokens"], 220)
        self.assertEqual(result["usage"]["cost"], 1.0)

    def test_an_error_keeps_what_was_done_before_it(self) -> None:
        self.choose_model()
        result = self.chat(
            design(text("a", "Jam")),
            reply(None, call("save_project", name="Jam")),
            RuntimeError("429: try later"),
        )
        self.assertEqual(result["error"], "429: try later")
        self.assertEqual(
            [message["role"] for message in result["new_messages"]],
            ["assistant", "tool"],
        )
        actions = [a["action"] for a in result["canvas_state"]["__actions__"]]
        self.assertIn("saved_project_id", actions)
        self.assertEqual(result["canvas_state"]["__project_revision__"], 1)
        self.assertEqual(result["usage"]["prompt_tokens"], 100)

    def test_a_slow_model_is_stopped_and_keeps_what_was_done(self) -> None:
        self.choose_model()
        stopped = threading.Event()
        rounds = iter([reply(None, edit({"op": "add_page"}))])

        async def complete(**_: Any) -> object:
            for answer in rounds:
                return answer
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                stopped.set()
                raise
            return None

        with (
            patch.object(litellm, "acompletion", complete),
            patch.object(ai_chat, "TURN_SECONDS", 0.2),
        ):
            result = self.client.post(
                "/api/ai/chat",
                json={
                    "messages": [{"role": "user", "content": "Go on"}],
                    "canvas_state": design(),
                },
            ).json()
        self.assertTrue(stopped.is_set())
        self.assertIn("The model took longer than", result["error"])
        self.assertEqual(len(result["canvas_state"]["pageLayouts"]), 2)

    def test_closing_the_request_stops_the_model(self) -> None:
        self.choose_model()
        stopped = threading.Event()

        async def complete(**_: Any) -> object:
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                stopped.set()
                raise
            return None

        async def is_disconnected() -> bool:
            return True

        request = ai_chat.ChatRequest(
            messages=[{"role": "user", "content": "Go on"}], canvas_state=design()
        )
        gone = cast(Any, SimpleNamespace(is_disconnected=is_disconnected))
        with (
            patch.object(litellm, "acompletion", complete),
            self.assertRaises(routes_ai.HTTPException) as caught,
        ):
            asyncio.run(routes_ai.chat_with_agent(request, gone))
        self.assertEqual(caught.exception.status_code, 499)
        self.assertTrue(stopped.is_set())

    def test_only_a_model_that_sees_gets_pictures(self) -> None:
        for can_see in (False, True):
            with self.subTest(can_see=can_see):
                self.sent.clear()
                self.choose_model(vision_capable=can_see)
                wish = reply(None, call("request_visual_preview"))
                result = self.chat(
                    design(),
                    wish,
                    reply("Done."),
                    current_canvas_b64="cGljdHVyZQ==",
                )
                offered = [tool["function"]["name"] for tool in self.sent[0]["tools"]]
                self.assertEqual("request_visual_preview" in offered, can_see)
                sent = json.dumps(self.sent[0]["messages"])
                self.assertEqual("image_url" in sent, can_see)
                actions = result["canvas_state"].get("__actions__", [])
                self.assertEqual(len(actions), int(can_see))
                # The preview ends the turn, because the editor has to take the picture.
                self.assertEqual(len(self.sent), 1 if can_see else 2)
                with Session(self.engine) as session:
                    for model in session.exec(select(AIModelConfig)).all():
                        session.delete(model)
                    session.commit()

    def test_the_log_has_each_message_once_and_an_end(self) -> None:
        self.choose_model()
        turn = (reply(None, edit({"op": "add_page"})), reply("Done."))
        with patch.object(ai_chat, "MAX_TRACES", 3):
            self.chat(design(), *turn, message="First", conv_id=5)
            with Session(self.engine) as session:
                first = [
                    json.loads(trace.request_messages_json)
                    for trace in session.exec(select(AITraceLog)).all()
                ]
            self.assertEqual(
                [[m["role"] for m in messages] for messages in first],
                [["system", "user"], ["tool"]],
            )
            self.chat(design(), *turn, message="Second", conv_id=5)
        with Session(self.engine) as session:
            traces = session.exec(select(AITraceLog)).all()
        self.assertEqual([trace.id for trace in traces], [2, 3, 4])
        later = json.loads(traces[1].request_messages_json)
        self.assertEqual([message["role"] for message in later], ["user"])

    def test_the_fixed_part_is_short(self) -> None:
        self.choose_model()
        self.chat(design(), reply("Done."))
        fixed = len(self.sent[0]["messages"][0]["content"]) + len(
            json.dumps(self.sent[0]["tools"], separators=(",", ":"))
        )
        self.assertLess(fixed, 14_000)


class ToolTests(AssistantTestCase):
    def test_wrong_values_are_refused_with_the_reason(self) -> None:
        for patch_, reason in (
            ({"x": "10"}, "x.float: Input should be a valid number"),
            ({"size": "24"}, "size"),
            ({"pageIndex": 1}, "Page 1 not found"),
        ):
            with self.subTest(patch=patch_):
                canvas = design(text("a", "Jam"))
                before = json.dumps(canvas)
                result = execute_tool(
                    "edit_design",
                    {
                        "operations": [
                            {"op": "update_element", "id": "a", "patch": {"y": 5}},
                            {"op": "update_element", "id": "a", "patch": patch_},
                        ]
                    },
                    canvas,
                )
                self.assertTrue(result.startswith("Error: "), result)
                self.assertIn(reason, result)
                self.assertEqual(json.dumps(canvas), before)

    def test_html_replaces_the_page_that_was_named(self) -> None:
        canvas = design(
            pageLayouts=[
                {"pageIndex": 1, "htmlContent": "second"},
                {"pageIndex": 0, "htmlContent": "first"},
            ]
        )
        operation = {"op": "set_page_html", "page_index": 1, "html": "<p>new</p>"}
        execute_tool("edit_design", {"operations": [operation]}, canvas)
        pages = {p["pageIndex"]: p["htmlContent"] for p in canvas["pageLayouts"]}
        self.assertEqual(pages, {0: "first", 1: "<p>new</p>"})
        self.assertEqual(canvas["currentPage"], 1)

    def test_a_landscape_label_stays_landscape(self) -> None:
        canvas = design()
        operation = {"op": "set_geometry", "width_mm": 48, "height_mm": 25}
        execute_tool("edit_design", {"operations": [operation]}, canvas)
        self.assertEqual(
            (canvas["width"], canvas["height"], canvas["isRotated"]), (384, 200, False)
        )

    def test_a_preset_must_be_named(self) -> None:
        with Session(self.engine) as session:
            for name, width in (("Cable 40", 40), ("Cable 50", 50), ("Jar", 30)):
                session.add(LabelPreset(name=name, width_mm=width, height_mm=12))
            session.commit()
        canvas = design()
        for name, reason in (
            ("", "Give the name"),
            ("cable", "Choose one of Cable 40, Cable 50"),
            ("box", "No preset is called box"),
        ):
            result = execute_tool("apply_preset", {"preset_name": name}, canvas)
            self.assertIn(reason, result)
        self.assertEqual(canvas["width"], 384)
        execute_tool("apply_preset", {"preset_name": "jar"}, canvas)
        self.assertEqual((canvas["width"], canvas["height"]), (240, 96))

    def test_a_batch_without_records_keeps_the_old_ones(self) -> None:
        canvas = design(batchRecords=[{"name": "Ann"}])
        for arguments in (
            {},
            {"records": [{"name": "Ben"}]},
            {"variables_list": []},
            {"variables_sequence": {"start": 1, "end": 3}},
        ):
            result = execute_tool("set_batch_records", arguments, canvas)
            self.assertTrue(result.startswith("Error: "), result)
        self.assertEqual(canvas["batchRecords"], [{"name": "Ann"}])

    def test_long_data_is_read_before_it_is_replaced(self) -> None:
        records = [{"name": f"Jar {number}"} for number in range(21)]
        canvas = design(batchRecords=records)
        self.choose_model()
        self.chat(canvas, reply("Done."))
        shown = self.sent[0]["messages"][-1]["content"]
        self.assertNotIn("Jar 20", shown)
        self.assertIn("Call show_batch_records before you replace them", shown)
        self.assertEqual(
            json.loads(execute_tool("show_batch_records", {}, canvas)), records
        )
        canvas["batchRecords"] = records * 30
        self.assertIn("tell the user", execute_tool("show_batch_records", {}, canvas))

    def test_opening_a_project_shows_it_and_forgets_nothing(self) -> None:
        saved = projects.create_project(
            projects.ProjectCreate(
                name="Jam", canvas_state=design(text("a", "Plum"), dpi=300)
            ),
            db_engine=self.engine,
        )
        canvas = design()
        execute_tool("create_category", {"name": "Kitchen"}, canvas)
        result = execute_tool("load_project", {"project_id": saved.id}, canvas)
        self.assertIn('"text":"Plum"', result)
        self.assertEqual(canvas["dpi"], 300)
        self.assertEqual(
            [action["action"] for action in canvas["__actions__"]],
            ["refresh_projects", "loaded_project_id"],
        )

    def test_every_tool_describes_itself_without_references(self) -> None:
        for tool in tool_schemas(can_see=True):
            self.assertTrue(tool["function"]["description"])
            self.assertNotIn("$ref", json.dumps(tool))


class ProviderTests(AssistantTestCase):
    def payload(self, **changes: Any) -> JsonObject:
        return {
            "name": "Local",
            "provider": "custom",
            "base_url": "http://localhost:1234/v1",
            "use_env": False,
            "vertex_region": "",
            "models": [],
            **changes,
        }

    def test_a_custom_server_gets_the_name_as_typed_and_no_other_key(self) -> None:
        requests: list[tuple[str | None, JsonObject]] = []

        class Server(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers["Content-Length"])
                body = json.loads(self.rfile.read(length))
                requests.append((self.headers["Authorization"], body))
                answer = {
                    "id": "1",
                    "object": "chat.completion",
                    "created": 1,
                    "model": body["model"],
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {"role": "assistant", "content": "Hello"},
                        }
                    ],
                }
                data = json.dumps(answer).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format: str, *args: Any) -> None:
                pass

        server = HTTPServer(("127.0.0.1", 0), Server)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for use_env, key in ((False, "Bearer not-needed"), (True, "Bearer from-env")):
            for name in ("qwen3-8b", "openai/gpt-oss-20b"):
                with (
                    self.subTest(name=name, use_env=use_env),
                    patch.dict(os.environ, {"OPENAI_API_KEY": "from-env"}),
                ):
                    provider = AIProvider(
                        name="Local",
                        provider="custom",
                        base_url=f"http://127.0.0.1:{server.server_port}/v1",
                        use_env=use_env,
                    )
                    model = AIModelConfig(
                        provider_id=1, model_name=name, reasoning_effort="low"
                    )
                    request = ai_chat.ChatRequest(
                        messages=[{"role": "user", "content": "Hi"}],
                        canvas_state=design(),
                    )
                    result = asyncio.run(ai_chat.chat(request, provider, model, ()))
                    self.assertNotIn("error", result)
                    authorization, body = requests.pop()
                    self.assertEqual(authorization, key)
                    self.assertEqual(body["model"], name)
                    self.assertEqual(body["reasoning_effort"], "low")

    def test_a_custom_provider_needs_its_address(self) -> None:
        for address in ("", "localhost:1234"):
            response = self.client.post(
                "/api/ai/config", json=self.payload(base_url=address)
            )
            self.assertEqual(response.status_code, 400)
            self.assertIn("Enter the base URL of Local", response.json()["detail"])

    def test_the_environment_key_travels_only_protected(self) -> None:
        model = AIModelConfig(provider_id=1, model_name="qwen")
        for address, is_allowed in (
            ("http://192.168.1.20:1234/v1", False),
            ("HTTP://example.invalid/v1", False),
            ("https://example.invalid/v1", True),
            ("http://localhost:1234/v1", True),
            ("http://[::1]:1234/v1", True),
        ):
            with self.subTest(address=address):
                payload = self.payload(base_url=address, use_env=True)
                response = self.client.post("/api/ai/config", json=payload)
                self.assertEqual(response.status_code, 200 if is_allowed else 400)
                saved = AIProvider(
                    name="Old", provider="custom", base_url=address, use_env=True
                )
                if is_allowed:
                    ai_chat.provider_options(saved, model)
                    continue
                with self.assertRaisesRegex(ValueError, "would travel to Old"):
                    ai_chat.provider_options(saved, model)
                saved.use_env = False
                ai_chat.provider_options(saved, model)

    def test_a_saved_key_never_follows_to_another_server(self) -> None:
        created = self.client.post(
            "/api/ai/config", json=self.payload(api_key="first-key")
        ).json()
        moved = self.payload(id=created["id"], base_url="https://example.invalid/v1")
        for changes in ({}, {"use_env": True}, {"provider": "openai"}):
            response = self.client.post("/api/ai/config", json={**moved, **changes})
            self.assertEqual(response.status_code, 400, changes)
            self.assertIn("Enter its key again", response.json()["detail"])
        for changes in ({"clear_api_key": True}, {"api_key": "second-key"}):
            with self.subTest(changes=changes):
                response = self.client.post("/api/ai/config", json={**moved, **changes})
                self.assertEqual(response.status_code, 200)

    def test_it_says_beforehand_what_is_missing(self) -> None:
        self.assertEqual(
            self.client.get("/api/ai/runtime").json(),
            {"available": True, "model": None},
        )
        self.choose_model(name="House model")
        self.assertEqual(
            self.client.get("/api/ai/runtime").json()["model"], "House model"
        )

    def test_a_short_key_does_not_spoil_words(self) -> None:
        self.choose_model(api_key="x")
        with Session(self.engine) as session:
            session.add(AIConversation(title="Next box", messages_json='["text"]'))
            session.commit()
        result = self.chat(design(text("a", "Extra")), reply("The next text."))
        self.assertNotIn("REDACTED", json.dumps(result))
        history = self.client.get("/api/ai/history").json()
        self.assertEqual(history[0]["title"], "Next box")
        self.assertEqual(
            redact_secrets("a secret-key b", ["secret-key"]), "a [REDACTED] b"
        )


class ExternalPromptTests(AssistantTestCase):
    def test_it_has_the_whole_design_but_no_picture_data(self) -> None:
        html = f"<p>start</p><img src='{PHOTO}'>{'<i>x</i>' * 800}<p>end</p>"
        canvas = design(
            pageLayouts=[{"pageIndex": 0, "htmlContent": html}],
            batchRecords=[{"name": f"Jar {number}"} for number in range(21)],
            __project_id__=3,
        )
        prompt = self.client.post(
            "/api/ai/manual/prompt-builder",
            json={"intent": "Make the end bigger", "canvas_state": canvas},
        ).json()["prompt"]
        self.assertIn("<p>start</p>", prompt)
        self.assertIn("<p>end</p>", prompt)
        self.assertIn("Jar 20", prompt)
        self.assertNotIn("show_batch_records", prompt)
        self.assertNotIn("A" * 300, prompt)
        self.assertIn("Make the end bigger", prompt)
        self.assertNotIn("request_visual_preview", prompt)


@unittest.skipUnless(os.name == "posix", "POSIX permissions")
class DatabasePermissionTests(unittest.TestCase):
    def test_other_accounts_cannot_read_the_keys(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "catlabel.db"
            path.touch(mode=0o644)
            engine = create_engine(f"sqlite:///{path}")
            self.addCleanup(engine.dispose)
            with (
                patch.object(database, "sqlite_file_name", str(path)),
                patch.object(database, "engine", engine),
            ):
                database.create_db_and_tables()
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
