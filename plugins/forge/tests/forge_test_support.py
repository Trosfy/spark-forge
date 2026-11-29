"""Shared fixtures for the forge command-line tests: a fake backend and an in-process CLI runner."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from forge import artifacts, cli, configuration  # noqa: E402
from forge.backend import (  # noqa: E402
    ArtifactFetchRequest,
    ArtifactRef,
    Backend,
    Capabilities,
    FetchedArtifact,
    ImageJobRequest,
    ImageModel,
    JobState,
    JobStatus,
    ModeOutcome,
    ModeResult,
    ModeSwitch,
    SubmittedJob,
)

FAKE_BACKEND_NAME = "fake"
FAKE_MAX_ARTIFACT_BYTES = 1024
FAKE_JOB_ID = "fake-job-1"
FAKE_ARTIFACT_ID = "forge/image/image_00001_.png"


class FakeBackend(Backend):
    name = FAKE_BACKEND_NAME

    def __init__(self, *, mode_supported: bool = False, artifact_content: bytes = b"fake-image-bytes"):
        self.mode_supported = mode_supported
        self.artifact_content = artifact_content
        self.submitted_requests: list[ImageJobRequest] = []
        self.failures: dict[str, Exception] = {}
        self.mode_set_calls: list[tuple[ModeSwitch, str | None, bool]] = []
        self.stored_for_later = False  # a backend that stores a submit and runs it later answers it as queued
        self.status = JobStatus(
            job_id=FAKE_JOB_ID,
            state=JobState.SUCCEEDED,
            artifacts=(ArtifactRef(FAKE_ARTIFACT_ID, "image_00001_.png", "image/png"),),
            failure_summary=None,
        )

    def capabilities(self) -> Capabilities:
        self._raise_scripted_failure("capabilities")
        return Capabilities(
            backend_version="fake-1",
            mode_supported=self.mode_supported,
            max_artifact_bytes=FAKE_MAX_ARTIFACT_BYTES,
            models=(
                ImageModel("z-image-turbo", "z_image", ("bf16", "nvfp4"), "nvfp4"),
                ImageModel("flux2-dev", "flux2", ("fp8", "nvfp4"), "nvfp4"),
            ),
        )

    def submit(self, request: ImageJobRequest) -> SubmittedJob:
        self._raise_scripted_failure("submit")
        self.submitted_requests.append(request)
        if self.stored_for_later:
            return SubmittedJob(job_id=FAKE_JOB_ID, state=JobState.ACCEPTED, phase="queued", pair=f"{request.model}/{request.quant}")
        return SubmittedJob(job_id=FAKE_JOB_ID, state=JobState.ACCEPTED)

    def job_status(self, job_id: str) -> JobStatus:
        self._raise_scripted_failure("job_status")
        return self.status

    def fetch_artifact(self, job_id: str, artifact_id: str, request: ArtifactFetchRequest) -> FetchedArtifact:
        self._raise_scripted_failure("fetch_artifact")
        return artifacts.write_bounded_artifact(
            io.BytesIO(self.artifact_content),
            request,
            max_bytes=FAKE_MAX_ARTIFACT_BYTES,
            declared_size=len(self.artifact_content),
            media_type="image/png",
        )

    def mode_status(self) -> ModeResult:
        self._raise_scripted_failure("mode_status")
        if not self.mode_supported:
            return ModeResult.unsupported()
        return ModeResult(ModeOutcome.REPORTED, {"state": "on"})

    def mode_set(
        self, switch: ModeSwitch, pair: str | None = None, allow_candidate: bool = False
    ) -> ModeResult:
        self._raise_scripted_failure("mode_set")
        if not self.mode_supported:
            return ModeResult.unsupported()
        self.mode_set_calls.append((switch, pair, allow_candidate))
        return ModeResult(ModeOutcome.ACCEPTED, {"desired": switch.value})

    def _raise_scripted_failure(self, operation: str) -> None:
        if operation in self.failures:
            raise self.failures[operation]


@dataclass(frozen=True)
class CliRun:
    exit_code: int
    document: dict
    stdout_text: str
    stderr_text: str

    @property
    def result(self) -> dict:
        return self.document["result"]

    @property
    def error(self) -> dict:
        return self.document["error"]

    def assert_failure(self, test_case, *, exit_code, code, message=None) -> None:
        actual = {"exit_code": self.exit_code, "code": self.error.get("code")}
        test_case.assertEqual(actual, {"exit_code": exit_code, "code": code}, message)


def write_config_file(directory: Path, entries: dict[str, str]) -> Path:
    config_path = directory / "config"
    config_path.write_text("".join(f"{key}={value}\n" for key, value in entries.items()), encoding="utf-8")
    return config_path


@contextlib.contextmanager
def isolated_environment(entries: dict[str, str]):
    """Run with only a FORGE_CONFIG file holding entries; no ambient FORGE_* variable leaks in."""
    with tempfile.TemporaryDirectory() as directory:
        config_path = write_config_file(Path(directory), entries)
        with mock.patch.dict(os.environ, {"FORGE_CONFIG": str(config_path)}, clear=True):
            yield


def run_cli(arguments: list[str], *, backend: Backend | None = None, config: dict[str, str] | None = None) -> CliRun:
    """Run one command in-process and check the output contract: one JSON object, one line."""
    entries = dict(config or {})
    factories = {}
    if backend is not None:
        entries["FORGE_BACKEND"] = FAKE_BACKEND_NAME
        factories[FAKE_BACKEND_NAME] = lambda configuration_values: backend
    stdout, stderr = io.StringIO(), io.StringIO()
    with isolated_environment(entries), mock.patch.dict(configuration.BACKEND_FACTORIES, factories):
        exit_code = cli.main(arguments, stdout=stdout, stderr=stderr)
    stdout_text = stdout.getvalue()
    assert stdout_text.endswith("\n") and stdout_text.count("\n") == 1, f"stdout is not one line: {stdout_text!r}"
    return CliRun(exit_code, json.loads(stdout_text), stdout_text, stderr.getvalue())
