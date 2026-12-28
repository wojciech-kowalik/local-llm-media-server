import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

import asyncio
import base64

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import llms_mcp  # noqa: E402


class FakeContext:
    def __init__(self):
        self.reports = []

    async def report_progress(self, progress, total=None, message=None):
        self.reports.append((progress, total, message))


class McpToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        os.environ.update(LLMS_URL="http://llms.test", LLMS_API_KEY="k", LLMS_OUT_DIR=self.tmp.name)
        self.requests = []
        self.reply = httpx.Response(200, json={})
        llms_mcp._transport = httpx.MockTransport(self._handle)
        self.addCleanup(setattr, llms_mcp, "_transport", None)

    def _handle(self, request):
        self.requests.append(request)
        return self.reply

    def test_transcribe_sends_file_key_and_language(self):
        audio = Path(self.tmp.name) / "a.wav"
        audio.write_bytes(b"RIFF")
        self.reply = httpx.Response(200, text="hello")
        self.assertEqual(llms_mcp.transcribe_audio(str(audio), language="en"), "hello")
        req = self.requests[0]
        self.assertEqual(req.headers["authorization"], "Bearer k")
        self.assertIn(b'name="language"', req.content)
        self.assertIn(b"RIFF", req.content)

    def test_transcribe_missing_file(self):
        with self.assertRaisesRegex(RuntimeError, "not found"):
            llms_mcp.transcribe_audio("/nope.wav")

    def _image_handler(self, status):
        def handle(request):
            self.requests.append(request)
            path = request.url.path
            if path in ("/v1/images/generations", "/v1/images/edits"):
                return httpx.Response(200, json={"model": "flux", "data": [{"url": "http://localhost:8780/v1/images/files/a.png", "seed": 7}]})
            if path == "/v1/images/files/a.png":
                return httpx.Response(200, content=b"\x89PNG")
            if path == "/logs/images":
                return httpx.Response(200, json={"entries": [{"ok": True, "model": "flux", "n": 1, "size": "1024x1024", "took_s": 40}]})
            return httpx.Response(200, json={"address": "http://192.168.5.73:8780", **status})
        return handle

    def test_generate_image_returns_url_and_saves_file(self):
        llms_mcp._transport = httpx.MockTransport(self._image_handler({"busy": False, "comfyui": {"running": True}}))
        ctx = FakeContext()
        out = json.loads(asyncio.run(llms_mcp.generate_image("fox", ctx, seed=7)))
        image = out["images"][0]
        self.assertEqual(image["url"], "http://192.168.5.73:8780/v1/images/files/a.png")
        self.assertEqual(Path(image["path"]).read_bytes(), b"\x89PNG")
        body = json.loads([r for r in self.requests if r.url.path == "/v1/images/generations"][0].content)
        self.assertEqual((body["prompt"], body["seed"], body["response_format"], "steps" in body), ("fox", 7, "url", False))
        self.assertEqual(ctx.reports[0], (0, 100, "queued: generating"))
        self.assertEqual(ctx.reports[-1], (100, 100, "done"))
        os.environ["LLMS_PUBLIC_URL"] = "http://llms.lan:9/"
        self.addCleanup(os.environ.pop, "LLMS_PUBLIC_URL")
        again = json.loads(asyncio.run(llms_mcp.generate_image("fox", FakeContext())))
        self.assertTrue(again["images"][0]["url"].startswith("http://llms.lan:9/v1"))

    def test_edit_image_uploads_references(self):
        def handle(request):
            self.requests.append(request)
            if request.url.path == "/v1/images/edits":
                return httpx.Response(200, json={"model": "qwen-edit", "data": [{"url": "http://x/v1/images/files/a.png", "seed": 1}]})
            if request.url.path == "/v1/images/files/a.png":
                return httpx.Response(200, content=b"\x89PNG")
            return httpx.Response(200, json={"busy": False, "comfyui": {"running": True}, "entries": [], "address": "http://h"})
        llms_mcp._transport = httpx.MockTransport(handle)
        ref = Path(self.tmp.name) / "me.png"
        ref.write_bytes(b"REFERENCE")
        out = json.loads(asyncio.run(llms_mcp.edit_image([str(ref)], "in Paris", FakeContext(), seed=2)))
        self.assertEqual(out["model"], "qwen-edit")
        req = [r for r in self.requests if r.url.path == "/v1/images/edits"][0]
        self.assertIn(b"REFERENCE", req.content)
        self.assertIn(b'name="seed"', req.content)
        png = b"\x89PNG-inline"
        encoded = base64.b64encode(png).decode()
        for given in (encoded, f"data:image/png;base64,{encoded}"):
            self.assertEqual(llms_mcp._load_image(given), ("image", png))
        self.assertEqual(llms_mcp._load_image("http://h/v1/images/files/a.png")[1], b"\x89PNG")
        self.assertEqual(self.requests[-1].headers["authorization"], "Bearer k")
        llms_mcp._load_image("http://elsewhere.test/v1/images/files/a.png")
        self.assertNotIn("authorization", self.requests[-1].headers)    # the key never leaves for other hosts
        with self.assertRaisesRegex(RuntimeError, "1 to 3"):
            asyncio.run(llms_mcp.edit_image([], "x", FakeContext()))
        with self.assertRaisesRegex(RuntimeError, "not found"):
            asyncio.run(llms_mcp.edit_image(["/nope.png"], "x", FakeContext()))

    def test_upload_image_gives_a_command_or_uploads(self):
        os.environ["LLMS_PUBLIC_URL"] = "http://llms.lan:9"
        self.addCleanup(os.environ.pop, "LLMS_PUBLIC_URL")
        command = json.loads(llms_mcp.upload_image())["upload_command"]
        self.assertIn("-F file=@", command)
        self.assertIn("http://llms.lan:9/v1/images/uploads", command)
        self.assertNotIn("Bearer k", command)                 # the key itself is never handed out
        self.reply = httpx.Response(200, json={"url": "http://localhost/v1/images/files/upload_a.png", "expires_in_s": 9})
        out = json.loads(llms_mcp.upload_image(base64.b64encode(b"\x89PNG").decode()))
        self.assertEqual(out["url"], "http://llms.lan:9/v1/images/files/upload_a.png")
        self.assertIn(b"\x89PNG", self.requests[-1].content)

    def test_plan_uses_history_and_adds_comfy_start(self):
        llms_mcp._transport = httpx.MockTransport(self._image_handler({"busy": False, "comfyui": {"running": False}}))
        self.assertEqual(llms_mcp._plan("flux", 1, "1024x1024"), (55, "starting ComfyUI and generating"))
        llms_mcp._transport = httpx.MockTransport(self._image_handler({"busy": True, "comfyui": {"running": True}}))
        self.assertEqual(llms_mcp._plan("realvis", 2, "1024x1024"), (40, "waiting for the GPU"))

    def test_progress_ticks_while_waiting(self):
        orig_generate, orig_plan = llms_mcp._generate, llms_mcp._plan
        self.addCleanup(setattr, llms_mcp, "_generate", orig_generate)
        self.addCleanup(setattr, llms_mcp, "_plan", orig_plan)
        llms_mcp._plan = lambda model, n, size: (4, "generating")
        llms_mcp._generate = lambda body: (time.sleep(2.3), "{}")[1]
        ctx = FakeContext()
        asyncio.run(llms_mcp.generate_image("fox", ctx))
        ticks = ctx.reports[1:-1]
        self.assertGreaterEqual(len(ticks), 2)
        self.assertEqual([t[0] for t in ticks], sorted(t[0] for t in ticks))
        self.assertTrue(all(0 < t[0] <= 95 and "s left" in t[2] for t in ticks))

    def test_server_error_includes_detail_and_retry(self):
        self.reply = httpx.Response(503, json={"detail": "queue full"}, headers={"Retry-After": "30"})
        with self.assertRaisesRegex(RuntimeError, "queue full.*30"):
            llms_mcp.unload_models()

    def test_generate_image_passes_loras_only_when_given(self):
        llms_mcp._transport = httpx.MockTransport(self._image_handler({"busy": False, "comfyui": {"running": True}}))
        asyncio.run(llms_mcp.generate_image("fox", FakeContext(), model="juggernaut"))
        asyncio.run(llms_mcp.generate_image("fox", FakeContext(), model="juggernaut",
                                            loras=[{"name": "a.safetensors", "weight": 1.2}]))
        bodies = [json.loads(r.content) for r in self.requests if r.url.path == "/v1/images/generations"]
        self.assertNotIn("loras", bodies[0])
        self.assertEqual(bodies[1]["loras"], [{"name": "a.safetensors", "weight": 1.2}])

    def test_edit_image_sends_loras_as_json(self):
        llms_mcp._transport = httpx.MockTransport(self._image_handler({"busy": False, "comfyui": {"running": True}}))
        asyncio.run(llms_mcp.edit_image(["data:image/png;base64,iVBORw0KGgo="], "x", FakeContext(), loras=[{"name": "q.safetensors"}]))
        body = next(r for r in self.requests if r.url.path == "/v1/images/edits").content
        self.assertIn(b'[{"name": "q.safetensors"}]', body)

    def test_list_loras(self):
        self.reply = httpx.Response(200, json={"object": "list", "data": [{"id": "a.safetensors", "base_model": None, "size_mb": 1.0}],
                                               "max_per_request": 3, "max_weight": 2.0})
        out = json.loads(llms_mcp.list_loras())
        self.assertEqual((self.requests[0].url.path, out["loras"][0]["id"], out["max_per_request"]), ("/v1/loras", "a.safetensors", 3))

    def test_delete_images_reports_each_name(self):
        def handle(request):
            self.requests.append(request)
            if request.url.path != "/v1/images/files/a.png":     # the server answers 404 for anything else
                return httpx.Response(404, json={"detail": "not found"})
            return httpx.Response(204)
        llms_mcp._transport = httpx.MockTransport(handle)
        out = json.loads(llms_mcp.delete_images(["a.png", "gone.png", "../x.png"]))
        self.assertEqual(out["deleted"], ["a.png"])
        self.assertEqual(set(out["failed"]), {"gone.png", "../x.png"})
        self.assertTrue(all(r.method == "DELETE" for r in self.requests))
        self.assertIn("..%2Fx.png", str(self.requests[2].url))          # a name can never add path segments

    def test_purge_images_sends_confirm_and_filters(self):
        self.reply = httpx.Response(200, json={"deleted": 2, "names": ["a.png", "b.png"]})
        self.assertEqual(json.loads(llms_mcp.purge_images("all", 3600, True))["deleted"], 2)
        self.assertEqual(json.loads(self.requests[0].content), {"kind": "all", "older_than_s": 3600, "confirm": True})
        llms_mcp.purge_images()
        self.assertEqual(json.loads(self.requests[1].content), {"kind": "generated", "confirm": False})

    def test_list_models_and_unload(self):
        self.reply = httpx.Response(200, json={"data": [{"id": "flux"}]})
        self.assertEqual(json.loads(llms_mcp.list_models()), ["flux"])
        llms_mcp.unload_models("whisper")
        self.assertEqual(json.loads(self.requests[1].content), {"target": "whisper"})


class HttpTransportTests(unittest.TestCase):
    def setUp(self):
        s = llms_mcp.mcp.settings
        saved = (s.host, s.port, s.transport_security)
        llms_mcp.mcp._session_manager = None  # a session manager runs only once; each test builds a fresh app
        self.addCleanup(lambda: setattr(s, "transport_security", saved[2]) or setattr(s, "host", saved[0])
                        or setattr(s, "port", saved[1]))

    def _initialize(self, host_header):
        from starlette.testclient import TestClient
        body = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
        with TestClient(llms_mcp.mcp.streamable_http_app(), base_url=f"http://{host_header}") as c:
            return c.post("/mcp", json=body, headers={"Accept": "application/json, text/event-stream"}).status_code

    def test_lan_bind_accepts_lan_host_header(self):
        llms_mcp.configure_http("0.0.0.0", 8790)
        self.assertEqual(self._initialize("192.168.1.10:8790"), 200)

    def test_loopback_bind_keeps_host_check(self):
        llms_mcp.configure_http("127.0.0.1", 8790)
        self.assertEqual(self._initialize("192.168.1.10:8790"), 421)


if __name__ == "__main__":
    unittest.main()
