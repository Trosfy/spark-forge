"""One function per command: read the request, call the backend, return the result object."""
from __future__ import annotations

import argparse
import time
from collections.abc import Callable, Container, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from forge import audio_requests, licences, mesh_requests, models, reference_images, speech_requests
from forge.backend import (
    ArtifactFetchRequest,
    Backend,
    ImageJobRequest,
    ImageModel,
    JobStatus,
    ModeOutcome,
    ModeResult,
    ModeSwitch,
    SubmittedJob,
)
from forge.errors import ErrorCode, ForgeError
from forge.script_modules import model_registry

PRODUCER_BUSY_CODE = "producer_busy"
RETRY_AFTER_DETAIL_KEY = "retry_after_seconds"
IMAGE_MODALITY = "image"
AUDIO_MODALITY = "audio"
MODEL_CONFIG_KEY = "FORGE_MODEL"
QUANT_CONFIG_KEY = "FORGE_QUANT"


@dataclass(frozen=True)
class CommandContext:
    backend: Backend
    config: Mapping[str, str]


def run_capabilities(context: CommandContext, parsed_arguments: argparse.Namespace) -> dict[str, Any]:
    capabilities = context.backend.capabilities()
    licence_records = licences.load_licence_records()
    return {
        "backend_version": capabilities.backend_version,
        "mode_supported": capabilities.mode_supported,
        "max_artifact_bytes": capabilities.max_artifact_bytes,
        "models": [
            *(_model_listing(model, IMAGE_MODALITY, licence_records) for model in capabilities.models),
            *(
                _model_listing(model, AUDIO_MODALITY, licence_records)
                for model in _models_of_modality(AUDIO_MODALITY, audio_requests.AUDIO_LIMITS)
            ),
            *(
                _model_listing(model, mesh_requests.MESH_MODALITY, licence_records)
                for model in _models_of_modality(mesh_requests.MESH_MODALITY)
            ),
            *(
                _model_listing(model, speech_requests.SPEECH_MODALITY, licence_records)
                for model in _models_of_modality(speech_requests.SPEECH_MODALITY, speech_requests.SPEECH_LIMITS)
            ),
        ],
    }


def run_image(context: CommandContext, parsed_arguments: argparse.Namespace) -> dict[str, Any]:
    model = models.resolve_image_model(
        parsed_arguments.model or context.config[MODEL_CONFIG_KEY],
        parsed_arguments.quant or context.config.get(QUANT_CONFIG_KEY) or None,
    )
    record = licences.licence_for_model(model.name)
    clearance = licences.assess_clearance(
        record,
        commercial_safe_requested=parsed_arguments.commercial_safe,
        non_commercial_opt_in=parsed_arguments.allow_non_commercial,
    )
    licences.require_clearance(model.name, record, clearance)

    reference_paths = tuple(Path(raw_path) for raw_path in parsed_arguments.reference or ())
    if reference_paths:
        models.require_reference_support(model, len(reference_paths))
        reference_images.require_usable_reference_images(reference_paths)
    submitted = context.backend.submit(
        ImageJobRequest(
            model=model.name,
            quant=model.quant,
            prompt=parsed_arguments.prompt,
            seed=parsed_arguments.seed,
            width=parsed_arguments.width,
            height=parsed_arguments.height,
            steps=parsed_arguments.steps,
            guidance=parsed_arguments.guidance,
            lora=parsed_arguments.lora,
            reference_images=reference_paths,
        )
    )
    return {
        "job_id": submitted.job_id,
        "state": submitted.state,
        **stored_job_fields(submitted),
        "model": model.name,
        "quant": model.quant,
        "seed": parsed_arguments.seed,
        "licence": licences.licence_result(record, non_commercial_opt_in=parsed_arguments.allow_non_commercial),
    }


def stored_job_fields(submitted: SubmittedJob) -> dict[str, Any]:
    """The phase and pair of a job that a backend stored to run later; nothing for a backend that names none."""
    return {} if submitted.phase is None else {"phase": submitted.phase, "pair": submitted.pair}


def run_job_status(context: CommandContext, parsed_arguments: argparse.Namespace) -> dict[str, Any]:
    return _job_result(context.backend.job_status(parsed_arguments.job_id))


def run_job_cancel(context: CommandContext, parsed_arguments: argparse.Namespace) -> dict[str, Any]:
    cancel = getattr(context.backend, "cancel", None)
    if cancel is None:
        raise ForgeError(
            ErrorCode.UNSUPPORTED,
            f"backend '{context.backend.name}' cannot cancel a job; 'job cancel' is not available",
            {"operation": "job cancel", "backend": context.backend.name},
        )
    return _job_result(cancel(parsed_arguments.job_id))


def _job_result(status: JobStatus) -> dict[str, Any]:
    return {
        "job_id": status.job_id,
        "state": status.state,
        "terminal": status.state.is_terminal,
        "artifacts": [asdict(artifact) for artifact in status.artifacts],
        "failure_summary": status.failure_summary,
    }


def run_artifact_get(context: CommandContext, parsed_arguments: argparse.Namespace) -> dict[str, Any]:
    fetched = context.backend.fetch_artifact(
        parsed_arguments.job_id,
        parsed_arguments.artifact_id,
        ArtifactFetchRequest(
            destination=Path(parsed_arguments.destination).absolute(),
            expected_sha256=parsed_arguments.expected_sha256,
            overwrite=parsed_arguments.overwrite,
        ),
    )
    return {**asdict(fetched), "destination": str(fetched.destination)}


def run_mode_status(context: CommandContext, parsed_arguments: argparse.Namespace) -> dict[str, Any]:
    return _mode_result(context.backend, "mode status", context.backend.mode_status())


def run_mode_set(context: CommandContext, parsed_arguments: argparse.Namespace) -> dict[str, Any]:
    switch: ModeSwitch = parsed_arguments.switch
    backend = context.backend
    result = retry_while_producer_busy(
        lambda: backend.mode_set(
            switch,
            pair=getattr(parsed_arguments, "pair", None),
            allow_candidate=getattr(parsed_arguments, "allow_candidate", False),
        ),
        wait_seconds=getattr(parsed_arguments, "wait_seconds", 0.0),
    )
    return _mode_result(backend, f"mode {switch.value}", result)


def retry_while_producer_busy(send: Callable[[], ModeResult], wait_seconds: float) -> ModeResult:
    """Send again while the coordinator answers producer_busy and the caller's wait budget allows another try.

    Each pause is the coordinator's own retry_after_seconds. A refusal without that detail, or one that would end
    after the budget, is raised as it came.
    """
    deadline = time.monotonic() + wait_seconds
    while True:
        try:
            return send()
        except ForgeError as refusal:
            pause = refusal.details.get(RETRY_AFTER_DETAIL_KEY)
            retryable = (
                getattr(refusal.code, "value", refusal.code) == PRODUCER_BUSY_CODE
                and isinstance(pause, (int, float))
                and not isinstance(pause, bool)
                and pause > 0
                and time.monotonic() + pause <= deadline
            )
            if not retryable:
                raise
            time.sleep(pause)


def _mode_result(backend: Backend, operation: str, result: ModeResult) -> dict[str, Any]:
    if result.outcome is ModeOutcome.UNSUPPORTED:
        raise ForgeError(
            ErrorCode.UNSUPPORTED,
            f"backend '{backend.name}' has no mode; '{operation}' is not available",
            {"operation": operation, "backend": backend.name},
        )
    return {"outcome": result.outcome, "view": dict(result.view)}


def _model_listing(
    model: ImageModel, modality: str, licence_records: Mapping[str, licences.LicenceRecord]
) -> dict[str, Any]:
    record = licence_records.get(model.name)
    return {
        **asdict(model),
        "modality": modality,
        "weights_commercial_use": record is not None and record.weights_commercial_use,
        "licence_verified": record is not None and record.verified,
    }


def _models_of_modality(modality: str, accepted_names: Container[str] | None = None) -> list[ImageModel]:
    """The profiles of one modality in the shape of the image listing, limited to accepted_names when given."""
    listed = []
    for name in model_registry.available():
        profile = models.load_profile(name)
        if model_registry.modality_of(profile) == modality and (accepted_names is None or name in accepted_names):
            listed.append(
                ImageModel(
                    name=name,
                    family=profile["family"],
                    quants=tuple(model_registry.quants_of(profile)),
                    default_quant=profile.get("default_quant"),
                )
            )
    return listed
