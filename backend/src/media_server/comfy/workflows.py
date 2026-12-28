"""ComfyUI workflows: one builder per model family (Strategy), picked by WorkflowFactory (Factory).
The graphs live in comfyui/workflows/."""
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

SDXL_CHECKPOINTS = {"juggernaut": "Juggernaut-XL_v9_RunDiffusionPhoto_v2.safetensors",
                    "realvis": "RealVisXL_V5.0_fp16.safetensors"}
SDXL_NEGATIVE = "blurry, low quality, deformed, text, watermark"
DEFAULT_MODEL = "flux"
EDIT_MODEL = "qwen-edit"          # instruction editing that keeps faces / objects from reference images
MAX_REFERENCES = 3
# part of the qwen-edit graph itself, so it is not offered as a selectable LoRA
LIGHTNING_LORA = "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors"


# What each image model can do; served by /v1/models
MODEL_INFO = {
    "flux": {"description": "FLUX.1-dev: text to image, best quality, good with text", "capabilities": ["image_generation", "loras"]},
    "juggernaut": {"description": "Juggernaut XL: fast general purpose text to image", "capabilities": ["image_generation", "negative_prompt", "loras"]},
    "realvis": {"description": "RealVisXL: fast photorealistic text to image", "capabilities": ["image_generation", "negative_prompt", "loras"]},
    EDIT_MODEL: {"description": f"Qwen-Image-Edit 2511: new image from 1-{MAX_REFERENCES} reference images, keeping faces, "
                                "characters and objects", "capabilities": ["image_edit", "reference_images", "loras"]},
}


@dataclass
class ImageParams:
    prompt: str
    seed: int
    width: int
    height: int
    steps: Optional[int] = None
    cfg: Optional[float] = None
    negative_prompt: Optional[str] = None
    references: tuple[str, ...] = ()     # ComfyUI input file names (editing only); width/height 0 = follow the first one
    loras: tuple[tuple[str, float], ...] = ()     # (path under models/loras, weight)


class WorkflowBuilder(ABC):
    default_steps: int
    default_cfg: float

    @abstractmethod
    def build(self, p: ImageParams) -> dict:
        ...


class TemplateWorkflow(WorkflowBuilder):
    """A graph kept in comfyui/workflows/*.json (ComfyUI API format); the builder only fills in the request's values.
    The file is read on every build, so editing it takes effect without a restart."""

    def __init__(self, template: Path):
        self._template = template

    def _load(self) -> dict:
        return json.loads(self._template.read_text())


class FluxWorkflow(TemplateWorkflow):
    def __init__(self, template: Path, steps: int = 20, cfg: float = 3.5):
        super().__init__(template)
        self.default_steps, self.default_cfg = steps, cfg

    def build(self, p: ImageParams) -> dict:
        wf = self._load()
        wf["4"]["inputs"]["text"] = p.prompt
        wf["5"]["inputs"]["guidance"] = p.cfg or self.default_cfg
        wf["7"]["inputs"].update(width=p.width, height=p.height)
        wf["8"]["inputs"].update(seed=p.seed, steps=p.steps or self.default_steps)
        wf["10"]["inputs"]["filename_prefix"] = "media/flux"
        model, clip = ["1", 0], ["2", 0]
        for i, (name, weight) in enumerate(p.loras):      # chain of LoraLoader nodes after the UNet and text encoders
            node = str(80 + i)
            wf[node] = {"class_type": "LoraLoader", "inputs": {"model": model, "clip": clip, "lora_name": name,
                                                                "strength_model": weight, "strength_clip": weight}}
            model, clip = [node, 0], [node, 1]
        if p.loras:
            wf["4"]["inputs"]["clip"], wf["8"]["inputs"]["model"] = clip, model
        return wf


class SdxlWorkflow(TemplateWorkflow):
    default_steps, default_cfg = 28, 5.0

    def __init__(self, template: Path, model: str):
        super().__init__(template)
        self._model = model

    def build(self, p: ImageParams) -> dict:
        wf = self._load()
        wf["1"]["inputs"]["ckpt_name"] = SDXL_CHECKPOINTS[self._model]
        wf["2"]["inputs"]["text"] = p.prompt
        wf["3"]["inputs"]["text"] = p.negative_prompt or SDXL_NEGATIVE
        wf["4"]["inputs"].update(width=p.width, height=p.height)
        wf["5"]["inputs"].update(seed=p.seed, steps=p.steps or self.default_steps, cfg=p.cfg or self.default_cfg)
        wf["7"]["inputs"]["filename_prefix"] = f"media/{self._model}"
        model, clip = ["1", 0], ["1", 1]
        for i, (name, weight) in enumerate(p.loras):      # chain of LoraLoader nodes after the checkpoint
            node = str(10 + i)
            wf[node] = {"class_type": "LoraLoader", "inputs": {"model": model, "clip": clip, "lora_name": name,
                                                                "strength_model": weight, "strength_clip": weight}}
            model, clip = [node, 0], [node, 1]
        if p.loras:
            wf["2"]["inputs"]["clip"] = wf["3"]["inputs"]["clip"] = clip
            wf["5"]["inputs"]["model"] = model
        return wf


class QwenEditWorkflow(TemplateWorkflow):
    """Qwen-Image-Edit 2511 with the 4-step Lightning LoRA (graph of the official ComfyUI template).
    The template has MAX_REFERENCES LoadImage nodes (11, 12, ...); unused ones are removed."""
    default_steps, default_cfg = 4, 1.0

    def build(self, p: ImageParams) -> dict:
        wf = self._load()
        for i in range(1, MAX_REFERENCES + 1):
            if i <= len(p.references):
                wf[f"1{i}"]["inputs"]["image"] = p.references[i - 1]
            else:
                del wf[f"1{i}"]
                for node in ("30", "31"):
                    del wf[node]["inputs"][f"image{i}"]
        wf["30"]["inputs"]["prompt"] = p.prompt
        wf["31"]["inputs"]["prompt"] = p.negative_prompt or ""
        if p.width and p.height:     # otherwise the template's VAEEncode: the size of the first reference
            wf["40"] = {"class_type": "EmptySD3LatentImage", "inputs": {"width": p.width, "height": p.height, "batch_size": 1}}
        model = ["6", 0]
        for i, (name, weight) in enumerate(p.loras):      # chain after the built-in Lightning LoRA
            node = str(80 + i)
            wf[node] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": model, "lora_name": name,
                                                                         "strength_model": weight}}
            model = [node, 0]
        wf["50"]["inputs"]["model"] = model
        wf["50"]["inputs"].update(seed=p.seed, steps=p.steps or self.default_steps, cfg=p.cfg or self.default_cfg)
        return wf


class WorkflowFactory:
    def __init__(self, templates: Path, flux_steps: int = 20, flux_cfg: float = 3.5):
        self._builders: dict[str, WorkflowBuilder] = {
            "flux": FluxWorkflow(templates / "flux.json", flux_steps, flux_cfg),
            **{m: SdxlWorkflow(templates / "sdxl.json", m) for m in SDXL_CHECKPOINTS}}
        self._editor = QwenEditWorkflow(templates / f"{EDIT_MODEL}.json")

    @property
    def models(self) -> list[str]:
        return [*self._builders, EDIT_MODEL]

    @property
    def editor(self) -> WorkflowBuilder:
        return self._editor

    def resolve(self, model: str) -> str:
        return model if model in self._builders else DEFAULT_MODEL      # e.g. "dall-e-3" -> default

    def create(self, model: str) -> WorkflowBuilder:
        return self._builders[self.resolve(model)]
