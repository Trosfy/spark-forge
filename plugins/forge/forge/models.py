"""Resolves model profiles through the existing registry in scripts/model_registry.py."""
from __future__ import annotations

import contextlib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from forge.backend import ImageModel
from forge.errors import ErrorCode, ForgeError
from forge.script_modules import model_registry

IMAGE_MODALITY = "image"
# Families whose graph builder consumes the ref_images parameter, each with the most reference
# images one graph takes (None: no limit).
MAX_REFERENCE_IMAGES: dict[str, int | None] = {"flux2": None, "flux3_klein": 1}
REFERENCE_CAPABLE_FAMILIES = frozenset(MAX_REFERENCE_IMAGES)


@dataclass(frozen=True)
class ResolvedImageModel:
    name: str
    quant: str | None
    family: str


@contextlib.contextmanager
def registry_failures_as_forge_errors() -> Iterator[None]:
    """The registry reports problems with SystemExit; the command line reports ForgeError."""
    try:
        yield
    except SystemExit as failure:
        raise ForgeError(ErrorCode.INVALID_CONFIGURATION, str(failure.code)) from failure


def load_profile(model_name: str) -> dict[str, Any]:
    with registry_failures_as_forge_errors():
        return model_registry.load_profile(model_name)


def image_models() -> tuple[ImageModel, ...]:
    models = []
    for model_name in model_registry.available():
        profile = load_profile(model_name)
        if model_registry.modality_of(profile) == IMAGE_MODALITY:
            models.append(
                ImageModel(
                    name=model_name,
                    family=profile["family"],
                    quants=tuple(model_registry.quants_of(profile)),
                    default_quant=profile.get("default_quant"),
                )
            )
    return tuple(models)


def resolve_image_model(model_name: str, quant_name: str | None) -> ResolvedImageModel:
    if model_name not in model_registry.available():
        raise ForgeError(
            ErrorCode.UNKNOWN_MODEL,
            f"unknown model '{model_name}'",
            {"available": [model.name for model in image_models()]},
        )
    profile = load_profile(model_name)
    modality = model_registry.modality_of(profile)
    if modality != IMAGE_MODALITY:
        raise ForgeError(
            ErrorCode.MODEL_NOT_IMAGE,
            f"model '{model_name}' is a {modality} model, not an image model",
            {"modality": modality},
        )
    return ResolvedImageModel(
        name=model_name, quant=_effective_quant(model_name, profile, quant_name), family=profile["family"]
    )


def _effective_quant(model_name: str, profile: dict[str, Any], quant_name: str | None) -> str | None:
    quants = model_registry.quants_of(profile)
    if not quants:
        if quant_name:
            raise ForgeError(ErrorCode.UNKNOWN_QUANT, f"model '{model_name}' has no quant variants")
        return None
    chosen = quant_name or profile.get("default_quant") or (quants[0] if len(quants) == 1 else None)
    if chosen is None:
        raise ForgeError(
            ErrorCode.INVALID_ARGUMENT,
            f"model '{model_name}' has several quants and no default; pass --quant",
            {"available": quants},
        )
    if chosen not in quants:
        raise ForgeError(
            ErrorCode.UNKNOWN_QUANT,
            f"unknown quant '{chosen}' for model '{model_name}'",
            {"available": quants},
        )
    return chosen


def require_reference_support(model: ResolvedImageModel, reference_count: int) -> None:
    if model.family not in REFERENCE_CAPABLE_FAMILIES:
        raise ForgeError(
            ErrorCode.REFERENCE_UNSUPPORTED,
            f"model '{model.name}' (family '{model.family}') does not take reference images",
            {"reference_capable_families": sorted(REFERENCE_CAPABLE_FAMILIES)},
        )
    limit = MAX_REFERENCE_IMAGES[model.family]
    if limit is not None and reference_count > limit:
        raise ForgeError(
            ErrorCode.REFERENCE_UNSUPPORTED,
            f"model '{model.name}' (family '{model.family}') takes at most {limit} reference image(s), "
            f"not {reference_count}",
            {"max_reference_images": limit, "reference_images": reference_count},
        )
