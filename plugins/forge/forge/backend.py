"""The backend-neutral interface every forge backend implements.

A backend turns a job request into a job, reports the job's state, hands out the job's
artifacts and, when it has one, switches a mode. The command line talks only to this
interface; which backend runs is decided by configuration (see configuration.py).
"""
from __future__ import annotations

import enum
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar


class JobState(str, enum.Enum):
    """Lifecycle of a submitted job, as every backend reports it."""

    ACCEPTED = "accepted"  # the backend holds the job and has not started it
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"

    @property
    def is_terminal(self) -> bool:
        return self in (JobState.SUCCEEDED, JobState.FAILED)


class ModeSwitch(str, enum.Enum):
    ON = "on"
    OFF = "off"


class ModeOutcome(str, enum.Enum):
    UNSUPPORTED = "unsupported"  # the backend has no mode
    REPORTED = "reported"  # a status read succeeded
    ACCEPTED = "accepted"  # a switch was accepted; this does not mean the mode is ready


@dataclass(frozen=True)
class ModeResult:
    outcome: ModeOutcome
    view: Mapping[str, object] = field(default_factory=dict)

    @classmethod
    def unsupported(cls) -> ModeResult:
        return cls(ModeOutcome.UNSUPPORTED)


@dataclass(frozen=True)
class ImageModel:
    name: str
    family: str
    quants: tuple[str, ...]
    default_quant: str | None


@dataclass(frozen=True)
class Capabilities:
    backend_version: str | None
    mode_supported: bool
    max_artifact_bytes: int
    models: tuple[ImageModel, ...]


@dataclass(frozen=True)
class ImageJobRequest:
    """A text-to-image request; None for a size, step or guidance value means the model default."""

    model: str
    quant: str | None
    prompt: str
    seed: int
    width: int | None = None
    height: int | None = None
    steps: int | None = None
    guidance: float | None = None
    lora: str | None = None
    reference_images: tuple[Path, ...] = ()


@dataclass(frozen=True)
class AudioJobRequest:
    """A text-to-audio request; None for a duration means the model default."""

    model: str
    quant: str | None
    prompt: str
    seed: int
    lyrics: str | None = None
    duration_seconds: float | None = None


@dataclass(frozen=True)
class SpeechJobRequest:
    """A text-to-speech request; None for the voice means the first voice of the model."""

    model: str
    quant: str | None
    text: str
    seed: int
    voice: str | None = None


@dataclass(frozen=True)
class MeshJobRequest:
    """An image-to-3D request: one reference image and a seed."""

    model: str
    quant: str | None
    reference_image: Path
    seed: int


@dataclass(frozen=True)
class SubmittedJob:
    job_id: str
    state: JobState
    phase: str | None = None  # where a backend that stores a job first shows it, for example "queued"
    pair: str | None = None  # "<model>/<quant>" while the job waits


@dataclass(frozen=True)
class ArtifactRef:
    artifact_id: str
    filename: str
    media_type: str


@dataclass(frozen=True)
class JobStatus:
    job_id: str
    state: JobState
    artifacts: tuple[ArtifactRef, ...]
    failure_summary: str | None


@dataclass(frozen=True)
class ArtifactFetchRequest:
    destination: Path
    expected_sha256: str | None = None
    overwrite: bool = False


@dataclass(frozen=True)
class FetchedArtifact:
    destination: Path
    size_bytes: int
    sha256: str
    media_type: str
    digest_verified: bool


class Backend(ABC):
    name: ClassVar[str]

    @abstractmethod
    def capabilities(self) -> Capabilities:
        """Describe what this backend can run and the largest artifact it will hand out."""

    @abstractmethod
    def submit(self, request: ImageJobRequest) -> SubmittedJob:
        """Hand one image job to the backend; the job is ACCEPTED, not finished."""

    @abstractmethod
    def job_status(self, job_id: str) -> JobStatus:
        """Read a job's state and, once it has succeeded, its artifacts."""

    @abstractmethod
    def fetch_artifact(
        self, job_id: str, artifact_id: str, request: ArtifactFetchRequest
    ) -> FetchedArtifact:
        """Write one of the job's artifacts to request.destination.

        The backend refuses an artifact larger than its capability bound and one whose
        SHA-256 differs from request.expected_sha256, and leaves no partial file behind.
        """

    @abstractmethod
    def mode_status(self) -> ModeResult:
        """Read the backend's mode; a backend without a mode answers UNSUPPORTED."""

    @abstractmethod
    def mode_set(
        self, switch: ModeSwitch, pair: str | None = None, allow_candidate: bool = False
    ) -> ModeResult:
        """Ask for the mode to be switched; a backend without a mode answers UNSUPPORTED.

        pair names the `<profile>/<quant>` to load; None means the backend's default pair.
        allow_candidate lets the backend load a pair that has not passed qualification.
        """
