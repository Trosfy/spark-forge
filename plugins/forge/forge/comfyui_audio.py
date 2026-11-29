"""Builds the ComfyUI graph of a text-to-audio request for the plain ComfyUI backend."""
from __future__ import annotations

from typing import Any

from forge import models
from forge.backend import AudioJobRequest
from forge.script_modules import model_registry

AUDIO_OUTPUT_FILENAME_PREFIX = "forge/audio/audio"


def build_audio_graph(request: AudioJobRequest) -> dict[str, Any]:
    profile = models.load_profile(request.model)
    overrides: dict[str, Any] = {"lyrics": request.lyrics, "duration": request.duration_seconds}
    with models.registry_failures_as_forge_errors():
        return model_registry.build(
            profile, request.prompt, request.seed, AUDIO_OUTPUT_FILENAME_PREFIX, overrides, quant=request.quant
        )
