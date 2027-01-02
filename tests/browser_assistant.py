"""The assistant from the message to the changed label, with a model server of its own."""

from __future__ import annotations

import json
import queue
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast

from playwright.sync_api import expect

from tests.browser_support import EditorTestCase

JsonObject = dict[str, Any]


class ModelServer(ThreadingHTTPServer):
    """Speak the OpenAI API. Each request waits until the test answers it."""

    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _ModelHandler)
        self.requests: queue.Queue[JsonObject] = queue.Queue()
        self.answers: queue.Queue[JsonObject] = queue.Queue()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def answer(self, content: str | None = None, **edit: Any) -> None:
        message: JsonObject = {"role": "assistant", "content": content}
        if edit:
            arguments = json.dumps({"operations": [edit]})
            function = {"name": "edit_design", "arguments": arguments}
            message["tool_calls"] = [
                {"id": "call-1", "type": "function", "function": function}
            ]
        self.answers.put(message)


class _ModelHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        model = cast(ModelServer, self.server)
        length = int(self.headers["Content-Length"])
        model.requests.put(json.loads(self.rfile.read(length)))
        message = model.answers.get(timeout=30)
        choice = {"index": 0, "finish_reason": "stop", "message": message}
        body = {"id": "1", "object": "chat.completion", "created": 1, "model": "test"}
        data = json.dumps({**body, "choices": [choice]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: Any) -> None:
        pass


class AssistantTests(EditorTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.model = ModelServer()
        self.addCleanup(self.model.server_close)
        self.addCleanup(self.model.shutdown)
        self.page.goto(self.url)
        self.page.get_by_role("button", name="Start designing").click()
        expect(self.page.locator("canvas").first).to_be_visible()

    def _choose_model(self) -> None:
        body = {
            "name": "Local",
            "provider": "custom",
            "base_url": f"http://127.0.0.1:{self.model.server_port}/v1",
            "use_env": False,
            "vertex_region": "",
            "models": [
                {
                    "name": "Test model",
                    "model_name": "test",
                    "vision_capable": True,
                    "reasoning_effort": "",
                    "is_active": True,
                }
            ],
        }
        request = urllib.request.Request(
            f"{self.url}/api/ai/config",
            json.dumps(body).encode(),
            {"Content-Type": "application/json", "X-CatLabel-Client": "1"},
        )
        urllib.request.urlopen(request).close()

    def test_it_changes_the_label_while_the_user_looks_elsewhere(self) -> None:
        page = self.page
        page.get_by_role("button", name="Add text").click()
        page.get_by_role("textbox", name="Content").fill("Strawberry")
        page.get_by_role("tab", name="AI assistant").click()
        expect(page.get_by_text("Choose an AI provider and a model")).to_be_visible()
        self._choose_model()
        page.get_by_role("tab", name="Batch data").click()
        page.get_by_role("tab", name="AI assistant").click()
        expect(page.get_by_text("Model: Test model")).to_be_visible()

        page.get_by_role("textbox", name="Message to AI assistant").fill("Make it plum")
        page.get_by_role("button", name="Send message to AI assistant").click()
        sent = self.model.requests.get(timeout=30)["messages"][-1]["content"]
        design = json.loads(sent[0]["text"].splitlines()[-1])
        self.assertEqual(design["items"][0]["text"], "Strawberry")
        self.assertTrue(sent[1]["image_url"]["url"].startswith("data:image/png"))

        # Other settings, and a closed panel, used to end the request in silence.
        page.get_by_role("tab", name="Canvas and printer").click()
        expect(page.get_by_role("tab", name="AI assistant, working")).to_be_visible()
        page.set_viewport_size({"width": 1100, "height": 900})
        expect(page.get_by_role("tab", name="Canvas and printer")).to_be_hidden()
        element = design["items"][0]["id"]
        self.model.answer(op="update_element", id=element, patch={"text": "Plum"})
        self.model.requests.get(timeout=30)
        reply = "\n\n".join(f"Paragraph {number}" for number in range(60))
        self.model.answer(f"{reply}\n\nIt says plum now.")

        page.set_viewport_size({"width": 1440, "height": 900})
        page.get_by_role("tab", name="AI assistant", exact=True).click()
        expect(page.get_by_text("It says plum now.")).to_be_in_viewport()
        page.get_by_role("tab", name="Element and layout").click()
        page.get_by_role("button", name="Text: Plum").click()
        expect(page.get_by_role("textbox", name="Content")).to_have_value("Plum")
        page.get_by_role("button", name="Undo").click()
        expect(page.get_by_role("button", name="Text: Strawberry")).to_be_visible()
        self.assertEqual(self.page_errors, [])


if __name__ == "__main__":
    unittest.main()
