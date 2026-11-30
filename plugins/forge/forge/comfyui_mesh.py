"""Builds the ComfyUI graph of an image-to-3D request for the plain ComfyUI backend."""
from __future__ import annotations

from typing import Any

from forge import models
from forge.backend import MeshJobRequest
from forge.script_modules import model_registry

MESH_OUTPUT_FILENAME_PREFIX = "forge/mesh/mesh"


def build_mesh_graph(request: MeshJobRequest, uploaded_image_name: str) -> dict[str, Any]:
    """The graph for a reference picture that is already in ComfyUI's input folder under uploaded_image_name."""
    profile = models.load_profile(request.model)
    with models.registry_failures_as_forge_errors():
        return model_registry.build(
            profile,
            "",
            request.seed,
            MESH_OUTPUT_FILENAME_PREFIX,
            {"ref_images": [uploaded_image_name]},
            quant=request.quant,
        )
