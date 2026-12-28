"""Offline API and behaviour tests (no GPU, no model, no ComfyUI): python -m unittest discover tests -p "test_*.py" """
import asyncio
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient

from media_server.app import create_app
from media_server.config import Settings
from media_server.core.errors import ServiceError
from media_server.core.gpu import GpuCoordinator, GpuResource
from media_server.core.history import image_history
from media_server.core.events import EventBus
from media_server.whisper.engine import Segment, Transcript


class FakeResource(GpuResource):
    def __init__(self, name, idle_timeout=0, active=True):
        super().__init__(idle_timeout)
        self.name, self._active, self.released, self.evicted = name, active, 0, 0

    @property
    def active(self):
        return self._active

    async def release_vram(self):
        self.released += 1

    async def evict(self):
        self.evicted += 1
        self._active = False


class GpuBehaviourTests(unittest.IsolatedAsyncioTestCase):
    async def test_other_resources_release_vram_but_not_the_one_in_use(self):
        a, b = FakeResource("a"), FakeResource("b")
        async with GpuCoordinator([a, b]).use(a):
            pass
        self.assertEqual((a.released, b.released), (0, 1))

    async def test_lock_released_when_the_job_raises(self):
        a = FakeResource("a")
        gpu = GpuCoordinator([a])
        with self.assertRaises(RuntimeError):
            async with gpu.use(a):
                raise RuntimeError("boom")
        self.assertFalse(gpu.busy)
        self.assertEqual(gpu.waiting, 0)

    async def test_use_refreshes_last_used(self):
        a = FakeResource("a", idle_timeout=100)
        a.last_used = time.time() - 90
        async with GpuCoordinator([a]).use(a):
            pass
        self.assertGreater(a.unload_in_s(), 95)

    async def test_reap_evicts_only_idle_resources(self):
        idle, fresh, never = FakeResource("i", 10), FakeResource("f", 10), FakeResource("n", 0)
        idle.last_used = time.time() - 60
        never.last_used = time.time() - 9999
        for r in (idle, fresh, never):
            await r.reap_if_idle()
        self.assertEqual((idle.evicted, fresh.evicted, never.evicted), (1, 0, 0))


class UnloadCountdownTests(unittest.TestCase):
    def test_none_when_not_loaded_or_no_timeout(self):
        self.assertIsNone(FakeResource("a", 60, active=False).unload_in_s())
        self.assertIsNone(FakeResource("a", 0, active=True).unload_in_s())

    def test_counts_down_and_never_goes_negative(self):
        r = FakeResource("a", 60)
        r.last_used = time.time() - 20
        self.assertIn(r.unload_in_s(), (39, 40))
        r.last_used = time.time() - 500
        self.assertEqual(r.unload_in_s(), 0)


class SettingsTests(unittest.TestCase):
    def test_from_env_parses_and_applies_defaults(self):
        keys = {"MEDIA_PORT": "9000", "MEDIA_MAX_QUEUE": "0", "WHISPER_LOG_TEXT": "0", "COMFY_DIR": "/opt/comfy"}
        old = {k: os.environ.get(k) for k in keys}
        os.environ.update(keys)
        try:
            s = Settings.from_env()
        finally:
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.assertEqual((s.port, s.max_queue, s.whisper_log_text, s.comfy_dir), (9000, 0, False, Path("/opt/comfy")))
        self.assertEqual(s.whisper_idle_unload, Settings.whisper_idle_unload)

    def test_derived_paths(self):
        s = Settings(root=Path("/x/backend"), comfy_port=1234)
        self.assertEqual((s.comfy_url, s.log_dir, s.out_dir), ("http://127.0.0.1:1234", Path("/x/backend/logs"), Path("/x/backend/output")))


class HistoryPersistenceTests(unittest.TestCase):
    def test_history_survives_restart_newest_first(self):
        with tempfile.TemporaryDirectory() as d:
            s = Settings(root=Path(d))
            s.ensure_dirs()
            h = image_history(s, EventBus())
            for i in range(3):
                h.add({"prompt": f"p{i}", "ok": True})
            for handler in h._log.handlers:
                handler.flush()
            restored = image_history(s, EventBus())
            self.assertEqual([e["prompt"] for e in restored.recent(10)], ["p2", "p1", "p0"])


class ApiTestBase(unittest.TestCase):
    API_KEY = ""
    MAX_UPLOAD_MB = 1

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.settings = Settings(root=Path(self._tmp.name), api_key=self.API_KEY, max_upload_mb=self.MAX_UPLOAD_MB,
                                 host="127.0.0.1")
        self.settings.ensure_dirs()
        self.app = create_app(self.settings)
        self.c = self.app.state.container
        self.client = TestClient(self.app)       # no `with`: the idle reaper / ComfyUI shutdown are not started

    def fake_transcribe(self, text="hello world", fail=None):
        def run(path, language, prompt, temperature):
            if fail:
                raise RuntimeError(fail)
            return Transcript(text, language or "en", 1.5, [Segment(0.0, 1.5, text)])
        self.c.whisper.transcribe = run


class PublicApiTests(ApiTestBase):
    def test_health_is_open_and_not_cached(self):
        r = self.client.get("/health")
        self.assertEqual((r.status_code, r.json()), (200, {"status": "ok"}))
        self.assertEqual(r.headers["cache-control"], "no-cache")

    def test_models_lists_whisper_and_image_models(self):
        ids = [m["id"] for m in self.client.get("/v1/models").json()["data"]]
        self.assertIn("whisper-1", ids)
        self.assertIn("flux", ids)
        data = {m["id"]: m for m in self.client.get("/v1/models").json()["data"]}
        self.assertIn("reference_images", data["qwen-edit"]["capabilities"])
        self.assertEqual(data["whisper-1"]["capabilities"], ["transcription"])
        self.assertTrue(all(m["description"] for m in data.values()))

    def test_status_reports_idle_countdown(self):
        self.c.whisper._model = object()                  # pretend the model is loaded
        w = self.client.get("/status").json()["whisper"]
        self.assertTrue(w["loaded"])
        self.assertEqual(w["idle_timeout_s"], self.settings.whisper_idle_unload)
        self.assertLessEqual(w["unload_in_s"], self.settings.whisper_idle_unload)

    def test_status_has_no_countdown_when_nothing_loaded(self):
        w = self.client.get("/status").json()
        self.assertIsNone(w["whisper"]["unload_in_s"])
        self.assertFalse(w["comfyui"]["running"])
        self.assertIsNone(w["comfyui"]["unload_in_s"])

    def test_status_includes_system_info(self):
        self.c.system.snapshot = lambda: {"cpu": {"name": "X", "threads": 8, "util_percent": 5, "load_1m": 0.5}, "ram": {"used_mb": 1, "total_mb": 2}}
        self.assertEqual(self.client.get("/status").json()["system"]["ram"], {"used_mb": 1, "total_mb": 2})

    def test_unknown_log_and_bad_unload_target(self):
        self.assertEqual(self.client.get("/logs/nope/tail").status_code, 404)
        self.assertEqual(self.client.post("/unload", json={"target": "nope"}).status_code, 400)

    def test_unload_whisper_frees_the_model(self):
        self.c.whisper._model = object()
        r = self.client.post("/unload", json={"target": "whisper"})
        self.assertEqual(r.json()["unloaded"], ["whisper"])
        self.assertFalse(self.c.whisper.active)

    def test_unload_refused_while_busy(self):
        async def hold():
            async with self.c.gpu.exclusive():
                return self.client.post("/unload", json={"target": "all"}).status_code
        self.assertEqual(asyncio.run(hold()), 409)


class AuthTests(ApiTestBase):
    API_KEY = "s3cret"

    def test_protected_routes_need_the_key(self):
        for path in ("/status", "/v1/models", "/logs/whisper"):
            self.assertEqual(self.client.get(path).status_code, 401, path)
            self.assertEqual(self.client.get(path, headers={"Authorization": "Bearer wrong"}).status_code, 401, path)
            self.assertEqual(self.client.get(path, headers={"Authorization": "Bearer s3cret"}).status_code, 200, path)

    def test_health_stays_open(self):
        self.assertEqual(self.client.get("/health").status_code, 200)

    def test_transcription_and_image_endpoints_are_protected(self):
        self.assertEqual(self.client.post("/v1/images/generations", json={"prompt": "x"}).status_code, 401)
        files = {"file": ("a.wav", b"123", "audio/wav")}
        self.assertEqual(self.client.post("/v1/audio/transcriptions", files=files).status_code, 401)

    def test_401_asks_for_a_bearer_token(self):
        r = self.client.get("/status")
        self.assertEqual((r.status_code, r.headers["www-authenticate"]), (401, "Bearer"))

    def test_scheme_is_required_and_case_insensitive(self):
        for value in ("s3cret", "Basic s3cret", "Token s3cret", "Bearers3cret", "Bearer", ""):
            r = self.client.get("/status", headers={"Authorization": value})
            self.assertEqual(r.status_code, 401, value)
        for value in ("bearer s3cret", "BEARER s3cret", "Bearer s3cret "):
            self.assertEqual(self.client.get("/status", headers={"Authorization": value}).status_code, 200, value)

    def test_non_ascii_token_is_a_401_not_a_500(self):
        r = self.client.get("/status", headers={"Authorization": "Bearer zażółć".encode("utf-8")})
        self.assertEqual(r.status_code, 401)


class AuthThrottleTests(ApiTestBase):
    API_KEY = "s3cret"

    def setUp(self):
        super().setUp()
        self.now = 1000.0
        self.c.auth._clock = lambda: self.now
        self.bad = {"Authorization": "Bearer wrong"}
        self.good = {"Authorization": "Bearer s3cret"}

    def fail(self, n):
        return [self.client.get("/status", headers=self.bad).status_code for _ in range(n)]

    def test_ten_failures_then_429_with_retry_after(self):
        self.assertEqual(self.fail(10), [401] * 10)
        r = self.client.get("/status", headers=self.bad)
        self.assertEqual(r.status_code, 429)
        self.assertGreaterEqual(int(r.headers["retry-after"]), 1)

    def test_blocked_client_is_refused_even_with_the_right_key(self):
        self.fail(11)
        self.assertEqual(self.client.get("/status", headers=self.good).status_code, 429)

    def test_block_lifts_after_the_window(self):
        self.fail(11)
        self.now += 61
        self.assertEqual(self.client.get("/status", headers=self.good).status_code, 200)

    def test_successful_requests_do_not_count(self):
        for _ in range(30):
            self.assertEqual(self.client.get("/status", headers=self.good).status_code, 200)
        self.assertEqual(self.fail(1), [401])

    def test_failures_are_per_ip(self):
        self.fail(11)
        other = TestClient(self.app, client=("10.0.0.9", 5000))
        self.assertEqual(other.get("/status", headers=self.good).status_code, 200)

    def test_old_failures_expire_and_table_is_pruned(self):
        self.fail(5)
        self.now += 61
        self.fail(5)                                     # would be 10 without expiry; still below the limit
        self.assertEqual(self.client.get("/status", headers=self.good).status_code, 200)
        self.now += 61
        self.client.get("/status", headers=self.good)
        self.assertEqual(self.c.auth._failures, {})

    def test_concurrent_failures_are_never_lost_or_crash(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(8) as ex:
            codes = list(ex.map(lambda _: self.client.get("/status", headers=self.bad).status_code, range(40)))
        self.assertTrue(set(codes) <= {401, 429})
        self.assertGreaterEqual(codes.count(401), 10)
        self.assertLessEqual(len(self.c.auth._failures["testclient"]), 40)

    def test_failure_is_logged(self):
        with self.assertLogs("media_server.auth", "WARNING"):
            self.fail(1)


class TranscriptionApiTests(ApiTestBase):
    def post(self, data=None, content=b"RIFFdata", name="a.wav"):
        return self.client.post("/v1/audio/transcriptions", files={"file": (name, content, "audio/wav")}, data=data or {})

    def test_json_response_and_history_entry(self):
        self.fake_transcribe("zażółć gęślą")
        r = self.post()
        self.assertEqual((r.status_code, r.json()["text"]), (200, "zażółć gęślą"))
        entry = self.c.whisper_history.recent(1)[0]
        self.assertEqual((entry["file"], entry["ok"], entry["language"]), ("a.wav", True, "en"))
        self.assertEqual(self.c.stats.counters["transcriptions"], 1)

    def test_text_and_srt_formats(self):
        self.fake_transcribe("hi")
        self.assertEqual(self.post({"response_format": "text"}).text.strip(), "hi")
        self.assertIn("-->", self.post({"response_format": "srt"}).text)

    def test_engine_failure_is_a_400_and_counted_as_error(self):
        self.fake_transcribe(fail="bad audio")
        r = self.post()
        self.assertEqual(r.status_code, 400)
        self.assertIn("bad audio", r.json()["detail"])
        self.assertEqual(self.c.stats.counters["errors"], 1)
        self.assertFalse(self.c.gpu.busy)                 # the GPU lock is not leaked

    def test_text_is_not_logged_when_disabled(self):
        self.c.transcriptions._s = Settings(root=self.settings.root, whisper_log_text=False)
        self.fake_transcribe("secret words")
        self.post()
        self.assertIsNone(self.c.whisper_history.recent(1)[0]["text"])

    def test_oversized_upload_rejected_by_content_length(self):
        r = self.post(content=b"0" * (3 * 1024 * 1024))
        self.assertEqual(r.status_code, 413)
        self.assertIn("1 MB", r.json()["detail"])

    def test_missing_file_is_a_validation_error(self):
        self.assertEqual(self.client.post("/v1/audio/transcriptions", data={}).status_code, 422)

    def test_full_queue_returns_503_with_retry_after(self):
        self.fake_transcribe()
        self.c.gpu.max_queue = 1

        async def scenario():
            res = self.c.whisper
            release = asyncio.Event()

            async def job():
                async with self.c.gpu.use(res):
                    await release.wait()
            tasks = [asyncio.create_task(job()) for _ in range(2)]
            await asyncio.sleep(0.05)
            try:
                async with self.c.gpu.use(res):
                    pass
            except ServiceError as e:
                return e.status, e.headers
            finally:
                release.set()
                await asyncio.gather(*tasks)
        self.assertEqual(asyncio.run(scenario()), (503, {"Retry-After": "30"}))


class ImageApiTests(ApiTestBase):
    def test_serves_generated_png(self):
        (self.settings.out_dir / "a.png").write_bytes(b"\x89PNG")
        r = self.client.get("/v1/images/files/a.png")
        self.assertEqual((r.status_code, r.headers["content-type"], r.content), (200, "image/png", b"\x89PNG"))

    def test_missing_file_is_404(self):
        self.assertEqual(self.client.get("/v1/images/files/none.png").status_code, 404)

    def test_path_traversal_is_blocked(self):
        (self.settings.root / "secret.txt").write_text("top secret")
        for p in ("..%2Fsecret.txt", "%2e%2e%2fsecret.txt", "..%2F..%2Fetc%2Fpasswd"):
            r = self.client.get(f"/v1/images/files/{p}")
            self.assertEqual(r.status_code, 404, p)
            self.assertNotIn("top secret", r.text)

    def test_prompt_is_required(self):
        self.assertEqual(self.client.post("/v1/images/generations", json={}).status_code, 422)

    def test_oversized_edit_is_rejected_from_content_length(self):
        r = self.client.post("/v1/images/edits", data={"prompt": "x"},
                             files=[("image", ("a.png", b"0" * (5 * 1024 * 1024)))])
        self.assertEqual((r.status_code, "image is larger" in r.json()["detail"]), (413, True))

    def test_uploaded_image_is_served_and_expires(self):
        jpg = b"\xff\xd8\xff-photo"
        r = self.client.post("/v1/images/uploads", files={"file": ("me.png", jpg)})
        path = r.json()["url"].replace("http://testserver", "")
        got = self.client.get(path)
        self.assertEqual((r.status_code, got.content, got.headers["content-type"]), (200, jpg, "image/jpeg"))
        file = self.settings.out_dir / path.rsplit("/", 1)[1]
        os.utime(file, (time.time() - 25 * 3600,) * 2)
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertFalse(file.exists())

    def test_upload_rejects_non_images_and_oversized_files(self):
        post = lambda data: self.client.post("/v1/images/uploads", files={"file": ("a.png", data)}).status_code
        self.assertEqual(post(b"<html>"), 400)
        self.assertEqual(post(b"\xff\xd8\xff" + b"0" * (1024 * 1024)), 413)

    def test_edits_accept_image_and_image_list_fields(self):
        seen = []

        async def generate(job, client, base_url):
            seen.append(job)
            return {"data": []}
        self.c.images.generate = generate
        files = [("image", ("a.png", b"A")), ("image[]", ("b.png", b"B"))]
        r = self.client.post("/v1/images/edits", data={"prompt": "x", "seed": "3"}, files=files)
        self.assertEqual(r.status_code, 200)
        self.assertEqual((seen[0].images, seen[0].model, seen[0].size, seen[0].seed), ([b"A", b"B"], "qwen-edit", "auto", 3))

    def test_edits_reject_missing_oversized_and_masked_uploads(self):
        post = lambda files: self.client.post("/v1/images/edits", data={"prompt": "x"}, files=files).status_code
        self.assertEqual(self.client.post("/v1/images/edits", data={"prompt": "x"}).status_code, 400)
        self.assertEqual(post([("image", ("a.png", b"0" * (1024 * 1024 + 1)))]), 413)
        self.assertEqual(post([("image", ("a.png", b"A")), ("mask", ("m.png", b"M"))]), 400)


if __name__ == "__main__":
    unittest.main()
