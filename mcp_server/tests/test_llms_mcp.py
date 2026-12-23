import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import llms_mcp  # noqa: E402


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

    def test_generate_image_saves_files(self):
        png = base64.b64encode(b"\x89PNG").decode()
        self.reply = httpx.Response(200, json={"model": "flux", "data": [{"b64_json": png, "seed": 7}]})
        result = llms_mcp.generate_image("fox", seed=7)
        out = json.loads(result[0])
        self.assertEqual(len(result), 2)
        self.assertEqual(result[1].data, b"\x89PNG")
        self.assertEqual(len(llms_mcp.generate_image("fox", include_image=False)), 1)
        self.assertEqual(Path(out["images"][0]["path"]).read_bytes(), b"\x89PNG")
        body = json.loads(self.requests[0].content)
        self.assertEqual((body["prompt"], body["seed"], "steps" in body), ("fox", 7, False))

    def test_server_error_includes_detail_and_retry(self):
        self.reply = httpx.Response(503, json={"detail": "queue full"}, headers={"Retry-After": "30"})
        with self.assertRaisesRegex(RuntimeError, "queue full.*30"):
            llms_mcp.unload_models()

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
