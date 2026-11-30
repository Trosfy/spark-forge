"""Resolves an image-to-3D model and builds its request."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from forge import models, reference_images
from forge.backend import MeshJobRequest
from forge.errors import ErrorCode, ForgeError
from forge.script_modules import model_registry

MESH_MODALITY = "3d"
DEFAULT_MESH_MODEL = "trellis-2"


@dataclass(frozen=True)
class ResolvedMeshModel:
    name: str
    quant: str | None


def resolve_mesh_model(model_name: str, quant_name: str | None) -> ResolvedMeshModel:
    """Find an image-to-3D profile and its quant, or refuse with the list of image-to-3D profiles."""
    mesh_names = mesh_model_names()
    if model_name not in mesh_names:
        raise ForgeError(ErrorCode.UNKNOWN_MODEL, f"unknown mesh model '{model_name}'", {"available": mesh_names})
    profile = models.load_profile(model_name)
    return ResolvedMeshModel(name=model_name, quant=models.effective_quant(model_name, profile, quant_name))


def build_mesh_request(model: ResolvedMeshModel, image_path: Path, seed: int) -> MeshJobRequest:
    """Check the reference picture and return the request."""
    reference_images.require_usable_reference_images((image_path,))
    return MeshJobRequest(model=model.name, quant=model.quant, reference_image=image_path, seed=seed)


def mesh_model_names() -> list[str]:
    return [
        name
        for name in model_registry.available()
        if model_registry.modality_of(models.load_profile(name)) == MESH_MODALITY
    ]
