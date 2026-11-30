"""Builds the ComfyUI graph of a text-to-speech request for the plain ComfyUI backend."""
from __future__ import annotations

from typing import Any

from forge import models
from forge.backend import SpeechJobRequest
from forge.script_modules import model_registry

SPEECH_OUTPUT_FILENAME_PREFIX = "forge/speech/speech"


def build_speech_graph(request: SpeechJobRequest) -> dict[str, Any]:
    profile = models.load_profile(request.model)
    with models.registry_failures_as_forge_errors():
        return model_registry.build(
            profile, request.text, request.seed, SPEECH_OUTPUT_FILENAME_PREFIX, {"voice": request.voice}, quant=request.quant
        )
