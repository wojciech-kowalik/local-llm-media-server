"""Offline unit tests (no GPU, no server): python -m unittest discover tests"""
import asyncio
import logging
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from media_server.comfy.workflows import ImageParams, WorkflowFactory
from media_server.core.errors import QueueFull
from media_server.core.events import TRANSCRIPTION, EventBus, RequestFinished
from media_server.core.gpu import GpuCoordinator, GpuResource, IdleReaper
from media_server.core.history import JsonLinesCodec, WhisperCodec
from media_server.core.logs import PollingFilter, ResetOnLimitHandler
from media_server.core.stats import StatsCollector
from media_server.whisper.engine import Segment, Transcript
from media_server.whisper.formats import get_formatter


class CodecTests(unittest.TestCase):
    def test_whisper_roundtrip(self):
        c = WhisperCodec()
        e = {"client": "1.2.3.4", "file": "a b.wav", "ok": True, "language": "pl", "audio_s": 2.5, "took_s": 0.4,
             "queued_s": 0.0, "format": "json", "chars": 3, "text": "zażółć"}
        _, line = c.encode(e)
        d = c.decode("2026-01-01 10:00:00,123 " + line)
        self.assertEqual((d["file"], d["text"], d["audio_s"]), ("a b.wav", "zażółć", 2.5))

    def test_whisper_error_and_garbage(self):
        c = WhisperCodec()
        _, line = c.encode({"client": "x", "file": "f", "ok": False, "error": "boom 'q'"})
        self.assertEqual(c.decode("2026-01-01 10:00:00,1 " + line)["error"], "boom 'q'")
        self.assertIsNone(c.decode("not a request line"))

    def test_json_lines(self):
        c = JsonLinesCodec()
        self.assertEqual(c.decode(c.encode({"a": 1})[1]), {"a": 1})
        self.assertIsNone(c.decode("{broken"))


class FormatTests(unittest.TestCase):
    t = Transcript("hi there", "en", 2.0, [Segment(0, 1.5, " hi"), Segment(1.5, 2, "there")])

    def test_srt_vtt(self):
        self.assertIn("00:00:00,000 --> 00:00:01,500", get_formatter("srt").render(self.t).body.decode())
        self.assertTrue(get_formatter("vtt").render(self.t).body.decode().startswith("WEBVTT"))

    def test_unknown_falls_back_to_json(self):
        self.assertEqual(get_formatter("bogus").render(self.t), {"text": "hi there"})


class WorkflowTests(unittest.TestCase):
    f = WorkflowFactory(ROOT.parent / "comfyui" / "workflows")

    def test_resolve_unknown_model(self):
        self.assertEqual(self.f.resolve("dall-e-3"), "flux")
        self.assertEqual(self.f.models, ["flux", "juggernaut", "realvis", "qwen-edit"])

    def test_defaults_and_overrides(self):
        wf = self.f.create("realvis").build(ImageParams("cat", 7, 512, 512))
        self.assertEqual((wf["5"]["inputs"]["steps"], wf["5"]["inputs"]["cfg"]), (28, 5.0))
        wf = self.f.create("flux").build(ImageParams("cat", 7, 512, 768, steps=4, cfg=2.0))
        self.assertEqual((wf["8"]["inputs"]["steps"], wf["7"]["inputs"]["height"]), (4, 768))


class StatsTests(unittest.TestCase):
    def test_counts(self):
        bus = EventBus()
        s = StatsCollector(bus)
        bus.publish(RequestFinished(TRANSCRIPTION, {"ok": True}))
        bus.publish(RequestFinished(TRANSCRIPTION, {"ok": False}))
        self.assertEqual((s.counters["transcriptions"], s.counters["errors"]), (1, 1))


class _Res(GpuResource):
    active = False

    async def release_vram(self): pass
    async def evict(self): pass


class QueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_rejects_when_queue_is_full_and_recovers(self):
        res = _Res()
        gpu = GpuCoordinator([res], max_queue=2)
        release = asyncio.Event()

        async def job():
            async with gpu.use(res):
                await release.wait()

        running = [asyncio.create_task(job()) for _ in range(3)]      # 1 running + 2 waiting = at the limit
        await asyncio.sleep(0.05)
        self.assertEqual(gpu.waiting, 2)
        with self.assertRaises(QueueFull) as cm:
            async with gpu.use(res):
                pass
        self.assertEqual((cm.exception.status, cm.exception.headers["Retry-After"]), (503, "30"))
        release.set()
        await asyncio.gather(*running)
        self.assertEqual((gpu.waiting, gpu.busy), (0, False))
        async with gpu.use(res):          # accepts work again
            pass

    async def test_zero_means_unlimited(self):
        res = _Res()
        gpu = GpuCoordinator([res], max_queue=0)
        release = asyncio.Event()

        async def job():
            async with gpu.use(res):
                await release.wait()

        tasks = [asyncio.create_task(job()) for _ in range(20)]
        await asyncio.sleep(0.05)
        self.assertEqual(gpu.waiting, 19)
        release.set()
        await asyncio.gather(*tasks)


class IdleReaperTests(unittest.IsolatedAsyncioTestCase):
    class _Res(GpuResource):
        """Inactive resource (holds nothing) that counts its evictions."""
        active = False

        def __init__(self, idle_timeout=0, age=0.0):
            super().__init__(idle_timeout)
            self.evicted = 0
            if age:
                self.last_used -= age

        async def release_vram(self):
            pass

        async def evict(self):
            self.evicted += 1

    class _Loaded(_Res):
        """Active resource (holds VRAM) that counts its evictions."""
        active = True

    async def _wait_until(self, predicate, timeout=2.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if predicate():
                return True
            await asyncio.sleep(0.01)
        return False

    async def test_reap_if_idle_evicts_only_when_truly_idle(self):
        idle = self._Loaded(idle_timeout=60, age=120)          # active + timed out -> evicted
        fresh = self._Loaded(idle_timeout=60, age=1)            # still inside the timeout
        forever = self._Loaded(idle_timeout=0, age=10_000)      # no timeout -> never reaped
        inactive = self._Res(idle_timeout=1, age=10_000)         # holds nothing -> not reaped

        for r in (idle, fresh, forever, inactive):
            await r.reap_if_idle()

        self.assertEqual(idle.evicted, 1)
        self.assertEqual(fresh.evicted, 0)
        self.assertEqual(forever.evicted, 0)
        self.assertEqual(inactive.evicted, 0)

    def test_unload_in_s_is_none_when_inactive_or_without_timeout(self):
        self.assertIsNone(self._Res(idle_timeout=60).unload_in_s())
        self.assertIsNone(self._Loaded(idle_timeout=0, age=10_000).unload_in_s())

    def test_unload_in_s_counts_down_and_never_goes_negative(self):
        r = self._Loaded(idle_timeout=60)
        r.last_used = time.time() - 10
        left = r.unload_in_s()
        self.assertIsInstance(left, int)
        self.assertGreaterEqual(left, 0)
        self.assertLessEqual(left, 60)

        r.last_used = time.time() - 10_000   # long overdue -> clamped to 0
        self.assertEqual(r.unload_in_s(), 0)

    async def test_background_reaper_evicts_idle_resource_and_stop_cancels(self):
        idle = self._Loaded(idle_timeout=1, age=60)      # already overdue
        keep = self._Loaded(idle_timeout=3600)           # used just now
        forever = self._Loaded(idle_timeout=0, age=10_000)

        coordinator = GpuCoordinator([idle, keep, forever])
        reaper = IdleReaper(coordinator, interval=0.01)
        reaper.start()

        self.assertTrue(await self._wait_until(lambda: idle.evicted >= 1))
        self.assertEqual(keep.evicted, 0)
        self.assertEqual(forever.evicted, 0)

        reaper.stop()
        await asyncio.sleep(0.05)
        after_stop = idle.evicted
        await asyncio.sleep(0.05)
        self.assertEqual(idle.evicted, after_stop)   # task cancelled: no further sweeps

    async def test_busy_coordinator_blocks_reaping(self):
        idle = self._Loaded(idle_timeout=1, age=60)
        coordinator = GpuCoordinator([idle])
        reaper = IdleReaper(coordinator, interval=0.01)

        async with coordinator.exclusive():
            reaper.start()
            await asyncio.sleep(0.05)
            self.assertTrue(coordinator.busy)
            self.assertEqual(idle.evicted, 0)   # GPU busy -> nothing is evicted

        self.assertTrue(await self._wait_until(lambda: idle.evicted >= 1))
        reaper.stop()


class LogLimitTests(unittest.TestCase):
    def test_file_is_reset_at_the_limit(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "x.log"
            h = ResetOnLimitHandler(path, maxBytes=1000, backupCount=0, encoding="utf-8")
            log = logging.getLogger("reset-test")
            log.propagate = False
            log.addHandler(h)
            log.setLevel(logging.INFO)
            for _ in range(500):
                log.info("x" * 50)
            h.close()
            self.assertLess(path.stat().st_size, 1100)       # never grows past the limit
            self.assertFalse(list(Path(d).glob("x.log.*")))   # and keeps no copies

    def test_polling_filter(self):
        f = PollingFilter()
        rec = lambda m, p, s: logging.LogRecord("a", 20, "", 0, "", ("1.2.3.4", m, p, "1.1", s), None)
        self.assertFalse(f.filter(rec("GET", "/status", 200)))
        self.assertFalse(f.filter(rec("GET", "/logs/server/tail?n=200", 200)))
        self.assertTrue(f.filter(rec("GET", "/status", 401)))
        self.assertTrue(f.filter(rec("POST", "/v1/audio/transcriptions", 200)))


if __name__ == "__main__":
    unittest.main()


class SystemMonitorTests(unittest.TestCase):
    def _proc(self, stat: str):
        import tempfile
        from pathlib import Path
        d = Path(tempfile.mkdtemp())
        (d / "cpuinfo").write_text("processor\t: 0\nmodel name\t: AMD  Ryzen 9 7950X\n")
        (d / "meminfo").write_text("MemTotal:       16384000 kB\nMemFree:  100 kB\nMemAvailable:    8192000 kB\n")
        (d / "stat").write_text(stat)
        return d

    def test_snapshot_reads_cpu_name_ram_and_utilisation(self):
        from media_server.core.system import SystemMonitor
        d = self._proc("cpu  100 0 100 800 0 0 0 0 0 0\n")
        m = SystemMonitor(str(d))
        first = m.snapshot()
        self.assertEqual(first["cpu"]["name"], "AMD Ryzen 9 7950X")
        self.assertEqual(first["cpu"]["util_percent"], 0)          # needs two samples
        self.assertEqual(first["ram"], {"used_mb": 8000, "total_mb": 16000})
        (d / "stat").write_text("cpu  200 0 200 900 0 0 0 0 0 0\n")  # +200 busy, +100 idle
        self.assertEqual(m.snapshot()["cpu"]["util_percent"], 67)

    def test_missing_proc_gives_none(self):
        from media_server.core.system import SystemMonitor
        self.assertIsNone(SystemMonitor("/nonexistent").snapshot())
