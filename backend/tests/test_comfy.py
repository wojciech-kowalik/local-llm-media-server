"""Offline tests of the ComfyUI client (mocked HTTP) and the image service (fake ComfyUI): no GPU needed."""
import base64
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import httpx

from media_server.comfy import files
from media_server.comfy.client import ComfyClient
from media_server.comfy.images import ImageJob, ImageService, parse_size
from media_server.comfy.loras import LoraCatalog
from media_server.comfy.workflows import LIGHTNING_LORA, ImageParams, WorkflowFactory
from media_server.config import Settings
from media_server.core.errors import QueueFull, ServiceError
from media_server.core.events import IMAGE, EventBus
from media_server.core.gpu import GpuCoordinator, GpuResource

PNG = b"\x89PNG-fake"
REAL_ASYNC_CLIENT = httpx.AsyncClient


def mock_comfy(handler):
    """Routes every httpx call made by ComfyClient to `handler` (and makes its polling sleeps instant)."""
    transport = httpx.MockTransport(handler)
    return (patch("media_server.comfy.client.httpx.AsyncClient",
                  lambda **kw: REAL_ASYNC_CLIENT(transport=transport, **kw)),
            patch("media_server.comfy.client.httpx.get",
                  lambda url, **kw: httpx.Client(transport=transport).get(url, **kw)),
            patch("media_server.comfy.client.asyncio.sleep", new=AsyncMock()))


class MockedHttpTestCase(unittest.IsolatedAsyncioTestCase):
    def use(self, handler):
        for p in mock_comfy(handler):
            p.start()
            self.addCleanup(p.stop)
        self.requests = []

    def client(self, running=lambda: True, timeout=600):
        return ComfyClient(Settings(comfy_port=8189, image_timeout=timeout), running)


def history_ok(pid="p1"):
    return {pid: {"status": {"status_str": "success", "messages": []},
                  "outputs": {"9": {"images": [{"filename": "a.png", "subfolder": "media", "type": "output"}]}}}}


class GenerateTests(MockedHttpTestCase):
    async def test_queues_polls_and_downloads_the_png(self):
        polls = {"n": 0}

        def handler(req):
            self.requests.append((req.method, req.url.path))
            if req.url.path == "/prompt":
                self.assertEqual(json.loads(req.content), {"prompt": {"1": "wf"}})
                return httpx.Response(200, json={"prompt_id": "p1"})
            if req.url.path == "/history/p1":
                polls["n"] += 1
                return httpx.Response(200, json={} if polls["n"] < 3 else history_ok())
            if req.url.path == "/view":
                self.assertEqual(dict(req.url.params), {"filename": "a.png", "subfolder": "media", "type": "output"})
                return httpx.Response(200, content=PNG)
            return httpx.Response(404)
        self.use(handler)
        self.assertEqual(await self.client().generate({"1": "wf"}), PNG)
        self.assertEqual(polls["n"], 3)                   # kept polling until the job finished

    async def test_rejected_workflow_is_a_400(self):
        self.use(lambda req: httpx.Response(400, text="invalid prompt: missing node"))
        with self.assertRaises(ServiceError) as cm:
            await self.client().generate({})
        self.assertEqual(cm.exception.status, 400)
        self.assertIn("missing node", cm.exception.detail)

    async def test_failed_generation_is_a_502_with_the_reason(self):
        def handler(req):
            if req.url.path == "/prompt":
                return httpx.Response(200, json={"prompt_id": "p1"})
            return httpx.Response(200, json={"p1": {"status": {"status_str": "error", "messages": [["x", "OOM"]]}}})
        self.use(handler)
        with self.assertRaises(ServiceError) as cm:
            await self.client().generate({})
        self.assertEqual(cm.exception.status, 502)
        self.assertIn("OOM", cm.exception.detail)

    async def test_comfy_dying_mid_generation_is_a_502(self):
        self.use(lambda req: httpx.Response(200, json={"prompt_id": "p1"}))
        with self.assertRaises(ServiceError) as cm:
            await self.client(running=lambda: False).generate({})
        self.assertEqual((cm.exception.status, cm.exception.detail), (502, "ComfyUI stopped running during generation"))

    async def test_timeout_is_a_504(self):
        def handler(req):
            if req.url.path == "/prompt":
                return httpx.Response(200, json={"prompt_id": "p1"})
            return httpx.Response(200, json={})              # never finishes
        self.use(handler)
        with self.assertRaises(ServiceError) as cm:
            await self.client(timeout=0).generate({})
        self.assertEqual(cm.exception.status, 504)


class WaitReadyTests(MockedHttpTestCase):
    async def test_returns_once_comfy_answers(self):
        calls = {"n": 0}

        def handler(req):
            calls["n"] += 1
            if calls["n"] < 3:
                raise httpx.ConnectError("not up yet")
            return httpx.Response(200, json={})
        self.use(handler)
        await self.client().wait_ready(died=lambda: False)
        self.assertEqual(calls["n"], 3)

    async def test_process_exit_during_startup_is_a_502(self):
        self.use(lambda req: httpx.Response(500))
        with self.assertRaises(ServiceError) as cm:
            await self.client().wait_ready(died=lambda: True)
        self.assertEqual(cm.exception.status, 502)

    async def test_gives_up_with_a_504(self):
        self.use(lambda req: httpx.Response(503))
        with self.assertRaises(ServiceError) as cm:
            await self.client().wait_ready(died=lambda: False, attempts=3)
        self.assertEqual(cm.exception.status, 504)


class FreeAndLastModelTests(MockedHttpTestCase):
    async def test_free_asks_comfy_to_unload_models(self):
        seen = {}

        def handler(req):
            seen.update(path=req.url.path, body=json.loads(req.content))
            return httpx.Response(200)
        self.use(handler)
        await self.client().free()
        self.assertEqual(seen, {"path": "/free", "body": {"unload_models": True, "free_memory": True}})

    async def test_free_swallows_connection_errors(self):
        def handler(req):
            raise httpx.ConnectError("down")
        self.use(handler)
        await self.client().free()                        # must not raise

    def test_last_model_reads_checkpoint_or_gguf_unet(self):
        def hist(node):
            return {"1": {"prompt": [0, "id", {"4": node}]}}
        for node, expected in (
                ({"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "sdxl.safetensors"}}, "sdxl.safetensors"),
                ({"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "flux.gguf"}}, "flux.gguf"),
                ({"class_type": "KSampler", "inputs": {}}, None)):
            for p in mock_comfy(lambda req, h=hist(node): httpx.Response(200, json=h)):
                p.start()
                self.addCleanup(p.stop)
            self.assertEqual(self.client().last_used(), (expected, []))
            patch.stopall()

    def test_last_model_is_none_on_errors_and_garbage(self):
        for handler in (lambda req: httpx.Response(200, text="not json"),
                        lambda req: httpx.Response(200, json={"1": {"prompt": []}}),
                        lambda req: (_ for _ in ()).throw(httpx.ConnectError("down"))):
            for p in mock_comfy(handler):
                p.start()
            self.assertEqual(self.client().last_used(), (None, []))
            patch.stopall()

    def test_last_used_lists_the_loras_of_the_workflow(self):
        graph = {"1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "sdxl.safetensors"}},
                 "10": {"class_type": "LoraLoader", "inputs": {"lora_name": "a.safetensors", "strength_model": 0.8}},
                 "11": {"class_type": "LoraLoaderModelOnly", "inputs": {"lora_name": "b.safetensors", "strength_model": 1.0}}}
        for p in mock_comfy(lambda req: httpx.Response(200, json={"1": {"prompt": [0, "id", graph]}})):
            p.start()
            self.addCleanup(p.stop)
        self.assertEqual(self.client().last_used(), ("sdxl.safetensors", [{"name": "a.safetensors", "weight": 0.8},
                                                                          {"name": "b.safetensors", "weight": 1.0}]))


class ParseSizeTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(parse_size("1024x768"), (1024, 768))
        self.assertEqual(parse_size("512X512"), (512, 512))

    def test_invalid_format_and_range(self):
        for bad in ("1024", "axb", "1024x", "x", "100x100", "4096x4096", "1024x255", "2049x1024", ""):
            with self.assertRaises(ServiceError, msg=bad) as cm:
                parse_size(bad)
            self.assertEqual(cm.exception.status, 400)


class FakeComfy(GpuResource):
    name = "comfyui"

    def __init__(self, fail=None):
        super().__init__(0)
        self.started, self.generated, self.fail = 0, [], fail
        self.uploaded = []
        self.client = self

    active = True

    async def release_vram(self): pass
    async def evict(self): pass

    async def ensure_started(self):
        self.started += 1

    async def upload(self, data, filename):
        self.uploaded.append(data)
        return f"llms/{filename}"

    async def generate(self, workflow):
        if self.fail:
            raise self.fail
        self.generated.append(workflow)
        return PNG + bytes([len(self.generated)])


class ImageServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.settings = Settings(root=Path(tmp.name), comfy_dir=Path(tmp.name) / "comfy")
        self.settings.ensure_dirs()
        self.bus, self.events = EventBus(), []
        self.bus.subscribe(IMAGE, self.events.append)

    def service(self, comfy=None):
        self.comfy = comfy or FakeComfy()
        return ImageService(self.settings, self.comfy, WorkflowFactory(self.settings.workflows_dir),
                            GpuCoordinator([self.comfy]), self.bus)

    def job(self, **kw):
        return ImageJob(**{"prompt": "a cat", "model": "flux", "n": 1, "size": "512x512", "response_format": "b64_json", **kw})

    async def test_b64_response_with_incrementing_seeds(self):
        r = await self.service().generate(self.job(n=3, seed=100), "1.2.3.4", "http://h/")
        self.assertEqual([d["seed"] for d in r["data"]], [100, 101, 102])
        self.assertEqual(base64.b64decode(r["data"][1]["b64_json"]), PNG + b"\x02")
        self.assertEqual((r["model"], self.comfy.started), ("flux", 1))     # ComfyUI is started once per request

    async def test_url_response_saves_files_and_returns_links(self):
        r = await self.service().generate(self.job(response_format="url", n=2), "c", "http://host:8780/")
        names = [d["url"].rsplit("/", 1)[1] for d in r["data"]]
        self.assertTrue(all(d["url"].startswith("http://host:8780/v1/images/files/") for d in r["data"]))
        self.assertEqual({p.name for p in self.settings.out_dir.iterdir()}, set(names))
        self.assertEqual(self.events[0].entry["files"], names)

    async def test_unknown_model_falls_back_to_default(self):
        r = await self.service().generate(self.job(model="dall-e-3"), "c", "http://h/")
        self.assertEqual(r["model"], "flux")

    async def test_params_reach_the_workflow(self):
        await self.service().generate(self.job(model="juggernaut", seed=7, steps=9, cfg=2.5, negative_prompt="ugly",
                                               size="768x512"), "c", "http://h/")
        wf = self.comfy.generated[0]
        self.assertEqual((wf["5"]["inputs"]["seed"], wf["5"]["inputs"]["steps"], wf["5"]["inputs"]["cfg"]), (7, 9, 2.5))
        self.assertEqual(wf["3"]["inputs"]["text"], "ugly")
        self.assertEqual((wf["4"]["inputs"]["width"], wf["4"]["inputs"]["height"]), (768, 512))

    async def test_validation_errors_happen_before_any_work(self):
        svc = self.service()
        for bad in (self.job(n=0), self.job(n=5), self.job(response_format="png"), self.job(size="10x10")):
            with self.assertRaises(ServiceError) as cm:
                await svc.generate(bad, "c", "http://h/")
            self.assertEqual(cm.exception.status, 400)
        self.assertEqual((self.comfy.started, self.events), (0, []))

    async def test_success_publishes_an_ok_event(self):
        await self.service().generate(self.job(seed=5, steps=12), "9.9.9.9", "http://h/")
        e = self.events[0].entry
        self.assertEqual((e["ok"], e["client"], e["prompt"], e["seed"], e["steps"]), (True, "9.9.9.9", "a cat", 5, 12))

    async def test_backend_failure_publishes_an_error_event_and_reraises(self):
        svc = self.service(FakeComfy(fail=ServiceError(502, "generation failed: OOM")))
        with self.assertRaises(ServiceError):
            await svc.generate(self.job(), "c", "http://h/")
        e = self.events[0].entry
        self.assertFalse(e["ok"])
        self.assertIn("OOM", e["error"])

    async def test_edit_uploads_references_and_follows_their_size(self):
        svc = self.service()
        ref = b"\x89PNG\r\n\x1a\n-ref"
        r = await svc.generate(self.job(model="gpt-image-1", size="auto", images=[ref, ref]), "c", "http://h/")
        wf = self.comfy.generated[0]
        self.assertEqual((r["model"], self.comfy.uploaded), ("qwen-edit", [ref, ref]))
        self.assertTrue(wf["12"]["inputs"]["image"].startswith("llms/"))
        self.assertEqual(wf["30"]["inputs"]["image2"], ["12", 0])
        self.assertNotIn("image3", wf["30"]["inputs"])
        self.assertEqual(wf["40"]["class_type"], "VAEEncode")
        self.assertEqual((self.events[0].entry["refs"], self.events[0].entry["size"]), (2, "auto"))

    async def test_edit_with_explicit_size_and_reference_cleanup(self):
        comfy = FakeComfy(fail=ServiceError(502, "OOM"))
        self.settings = Settings(root=self.settings.root, comfy_dir=self.settings.root)
        (self.settings.root / "input" / "llms").mkdir(parents=True)

        async def upload(data, filename):
            (self.settings.root / "input" / "llms" / filename).write_bytes(data)
            return f"llms/{filename}"
        comfy.upload = upload
        with self.assertRaises(ServiceError):
            await self.service(comfy).generate(self.job(images=[b"\xff\xd8\xff-jpg"]), "c", "http://h/")
        self.assertEqual(list((self.settings.root / "input" / "llms").iterdir()), [])
        wf = WorkflowFactory(self.settings.workflows_dir).editor.build(
            ImageParams("p", 1, 768, 512, references=("llms/a.png",)))
        self.assertEqual((wf["40"]["inputs"]["width"], wf["40"]["inputs"]["height"]), (768, 512))

    async def test_bad_edit_requests_are_rejected(self):
        svc = self.service()
        png = b"\x89PNG\r\n\x1a\n"
        for bad in (self.job(images=[]), self.job(images=[png] * 4), self.job(images=[b"GIF89a"]),
                    self.job(model="qwen-edit")):
            with self.assertRaises(ServiceError) as cm:
                await svc.generate(bad, "c", "http://h/")
            self.assertEqual(cm.exception.status, 400)
        self.assertEqual(self.comfy.started, 0)

    # --- LoRA (#30) ---

    def install_loras(self, *names, family="sdxl"):
        folder = self.settings.loras_dir / family
        folder.mkdir(parents=True, exist_ok=True)
        for n in names:
            (folder / n).write_bytes(b"x")

    async def test_without_loras_the_sdxl_graph_is_unchanged(self):
        await self.service().generate(self.job(model="juggernaut"), "c", "http://h/")
        wf = self.comfy.generated[0]
        self.assertEqual(set(wf), {"1", "2", "3", "4", "5", "6", "7"})
        self.assertEqual(wf["5"]["inputs"]["model"], ["1", 0])

    async def test_loras_are_chained_after_the_checkpoint(self):
        self.install_loras("a.safetensors", "b.safetensors")
        r = await self.service().generate(self.job(model="realvis", loras=[{"name": "a.safetensors"},
                                                                         {"name": "b.safetensors", "weight": 1.5}]),
                                          "c", "http://h/")
        wf = self.comfy.generated[0]
        self.assertEqual(r["model"], "realvis")
        self.assertEqual(wf["10"]["inputs"], {"model": ["1", 0], "clip": ["1", 1], "lora_name": "sdxl/a.safetensors",
                                              "strength_model": 0.8, "strength_clip": 0.8})
        self.assertEqual((wf["11"]["inputs"]["model"], wf["11"]["inputs"]["clip"], wf["11"]["inputs"]["strength_model"]),
                         (["10", 0], ["10", 1], 1.5))
        self.assertEqual((wf["5"]["inputs"]["model"], wf["2"]["inputs"]["clip"], wf["3"]["inputs"]["clip"]),
                         (["11", 0], ["11", 1], ["11", 1]))
        self.assertEqual(self.events[0].entry["loras"],
                         [{"name": "a.safetensors", "weight": 0.8}, {"name": "b.safetensors", "weight": 1.5}])

    async def test_bad_loras_are_422_before_any_work(self):
        self.install_loras("a.safetensors", "b.safetensors", "c.safetensors", "d.safetensors")
        svc = self.service()
        ok = {"name": "a.safetensors"}
        for loras in ([{"name": "nope.safetensors"}], [{"name": "../a.safetensors"}], [{"name": "/etc/passwd"}],
                      [{"name": "a.safetensors", "weight": 2.5}], [{"name": "a.safetensors", "weight": -1}],
                      [{"name": f"{x}.safetensors"} for x in "abcd"], [{"weight": 1}], [ok] * 4):
            with self.assertRaises(ServiceError, msg=loras) as cm:
                await svc.generate(self.job(model="juggernaut", loras=loras), "c", "http://h/")
            self.assertEqual(cm.exception.status, 422, loras)
        self.assertEqual((self.comfy.started, self.events), (0, []))

    async def test_sdxl_files_are_refused_for_flux_unknown_models_and_edits(self):
        self.install_loras("a.safetensors")
        svc = self.service()
        for bad in (self.job(loras=[{"name": "a.safetensors"}]), self.job(model="dall-e-3", loras=[{"name": "a.safetensors"}]),
                    self.job(images=[b"\x89PNG\r\n\x1a\n"], loras=[{"name": "a.safetensors"}])):     # an sdxl file
            with self.assertRaises(ServiceError) as cm:
                await svc.generate(bad, "c", "http://h/")
            self.assertEqual(cm.exception.status, 422)
        self.assertEqual(self.comfy.started, 0)

    def test_catalog_lists_only_safetensors_and_reads_the_base_model(self):
        self.install_loras("b.safetensors", "a.safetensors", "notes.txt", "x.ckpt")
        header = json.dumps({"__metadata__": {"ss_base_model_version": "sd_v1"}}).encode()
        (self.settings.loras_dir / "sdxl" / "sd15.safetensors").write_bytes(len(header).to_bytes(8, "little") + header)
        (self.settings.loras_dir / "sdxl" / "sub").mkdir()
        cat = LoraCatalog(self.settings.loras_dir)
        self.assertEqual([(m["id"], m["base_model"]) for m in cat.list()],
                         [("a.safetensors", None), ("b.safetensors", None), ("sd15.safetensors", "sd_v1")])
        with self.assertRaises(ServiceError) as cm:             # trained for another base model: never applied silently
            cat.resolve([{"name": "sd15.safetensors"}])
        self.assertEqual(cm.exception.status, 422)
        self.assertEqual(LoraCatalog(self.settings.root / "missing").list(), [])

    async def test_edit_loras_are_chained_after_lightning(self):
        self.install_loras("q.safetensors", LIGHTNING_LORA, family="qwen")
        svc = self.service()
        self.assertEqual([(m["id"], m["family"]) for m in svc.loras.list()], [("q.safetensors", "qwen")])
        await svc.generate(self.job(images=[b"\x89PNG\r\n\x1a\n"], loras=[{"name": "q.safetensors", "weight": 1.0}]),
                           "c", "http://h/")
        wf = self.comfy.generated[0]
        self.assertEqual(wf["80"]["inputs"], {"model": ["6", 0], "lora_name": "qwen/q.safetensors", "strength_model": 1.0})
        self.assertEqual(wf["50"]["inputs"]["model"], ["80", 0])
        self.assertEqual(wf["6"]["inputs"]["lora_name"], f"qwen/{LIGHTNING_LORA}")
        self.assertEqual(self.events[0].entry["loras"], [{"name": "q.safetensors", "weight": 1.0}])

    async def test_flux_loras_feed_the_sampler_and_the_text_encoder(self):
        self.install_loras("f.safetensors", family="flux")
        await self.service().generate(self.job(loras=[{"name": "f.safetensors", "weight": 1.0}]), "c", "http://h/")
        wf = self.comfy.generated[0]
        self.assertEqual(wf["80"]["inputs"], {"model": ["1", 0], "clip": ["2", 0], "lora_name": "flux/f.safetensors",
                                              "strength_model": 1.0, "strength_clip": 1.0})
        self.assertEqual((wf["8"]["inputs"]["model"], wf["4"]["inputs"]["clip"]), (["80", 0], ["80", 1]))

    # --- flux parameters (#31) ---

    async def test_flux_steps_and_cfg_reach_the_workflow_and_the_log(self):
        await self.service().generate(self.job(steps=30, cfg=4.0), "c", "http://h/")
        wf = self.comfy.generated[0]
        self.assertEqual((wf["8"]["inputs"]["steps"], wf["5"]["inputs"]["guidance"]), (30, 4.0))
        e = self.events[0].entry
        self.assertEqual((e["steps"], e["cfg"]), (30, 4.0))

    async def test_defaults_are_logged_as_what_really_ran(self):
        await self.service().generate(self.job(), "c", "http://h/")
        wf = self.comfy.generated[0]
        self.assertEqual((wf["8"]["inputs"]["steps"], wf["5"]["inputs"]["guidance"]), (20, 3.5))
        self.assertEqual((self.events[0].entry["steps"], self.events[0].entry["cfg"]), (20, 3.5))
        await self.service().generate(self.job(model="juggernaut"), "c", "http://h/")
        self.assertEqual((self.events[1].entry["steps"], self.events[1].entry["cfg"]), (28, 5.0))

    def test_flux_defaults_can_be_configured(self):
        wf = WorkflowFactory(self.settings.workflows_dir, flux_steps=30, flux_cfg=3.0).create("flux").build(
            ImageParams("p", 1, 512, 512))
        self.assertEqual((wf["8"]["inputs"]["steps"], wf["5"]["inputs"]["guidance"]), (30, 3.0))
        self.assertEqual((Settings().flux_steps, Settings().flux_guidance), (20, 3.5))

    async def test_steps_and_cfg_are_bounded(self):
        svc = self.service()
        for bad in (self.job(steps=0), self.job(steps=1000), self.job(cfg=0), self.job(cfg=-1), self.job(cfg=99)):
            with self.assertRaises(ServiceError) as cm:
                await svc.generate(bad, "c", "http://h/")
            self.assertEqual(cm.exception.status, 400)
        self.assertEqual(self.comfy.started, 0)

    async def test_queue_full_is_not_logged_as_a_failed_generation(self):
        comfy = FakeComfy()
        svc = ImageService(self.settings, comfy, WorkflowFactory(self.settings.workflows_dir),
                           GpuCoordinator([comfy], max_queue=0), self.bus)
        svc._gpu.use = lambda r: (_ for _ in ()).throw(QueueFull(1))
        with self.assertRaises(QueueFull):
            await svc.generate(self.job(), "c", "http://h/")
        self.assertEqual(self.events, [])


class ImageFilesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def touch(self, name, age_s=0):
        p = self.out / name
        p.write_bytes(b"x")
        os.utime(p, (time.time() - age_s,) * 2)

    def test_purge_scopes_and_age(self):
        for name, age in (("new.png", 0), ("old.png", 5000), ("upload_a.jpg", 0), ("upload_b.png", 5000), ("note.txt", 5000)):
            self.touch(name, age)
        self.assertEqual(files.purge(self.out, "generated", 1000), ["old.png"])
        self.assertEqual(files.purge(self.out, "uploads"), ["upload_a.jpg", "upload_b.png"])
        self.assertEqual(files.purge(self.out, "all"), ["new.png"])
        self.assertEqual([p.name for p in self.out.iterdir()], ["note.txt"])     # not an image: never touched

    def test_check_name_accepts_only_plain_image_names(self):
        for bad in ("", ".", "..", "../a.png", "/etc/passwd", "a/b.png", "a\\b.png", ".a.png", "a.txt", "a\0.png"):
            with self.assertRaises(ServiceError, msg=bad) as cm:
                files.check_name(bad)
            self.assertEqual(cm.exception.status, 400)
        self.assertEqual(files.check_name("1700_ab12.png"), "1700_ab12.png")

    def test_purge_rejects_bad_arguments(self):
        for kind, age in (("everything", None), ("all", -1)):
            with self.assertRaises(ServiceError) as cm:
                files.purge(self.out, kind, age)
            self.assertEqual(cm.exception.status, 422)

    def test_retention_only_removes_old_generated_images(self):
        for name, age in (("old.png", 3 * 86400), ("new.png", 0), ("upload_a.png", 3 * 86400)):
            self.touch(name, age)
        files.prune_generated(self.out, 0)
        self.assertEqual(len(list(self.out.iterdir())), 3)         # 0 = keep forever
        files.prune_generated(self.out, 2)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["new.png", "upload_a.png"])

    def test_annotate_flags_entries_whose_files_are_gone(self):
        self.touch("here.png")
        entries = [{"files": ["here.png", "gone.png"]}, {"files": ["here.png"]}, {"ok": False}]
        out = files.annotate(entries, self.out)
        self.assertEqual(out[0], {"files": ["here.png"], "deleted": ["gone.png"]})
        self.assertEqual(out[1:], entries[1:])


if __name__ == "__main__":
    unittest.main()
