"""Plain ComfyUI backend: talks only to ComfyUI's own HTTP API.

Routes used: GET /system_stats, POST /upload/image, POST /prompt, GET /queue,
GET /history/<id> and GET /view. It has no mode, knows no container and assumes no host
directory; the URL comes from configuration alone.
"""
from __future__ import annotations

import json
import posixpath
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from http.client import HTTPException, IncompleteRead
from pathlib import Path
from typing import Any

from forge import artifacts, comfyui_audio, comfyui_mesh, comfyui_speech, models
from forge.backend import (
    ArtifactFetchRequest,
    ArtifactRef,
    AudioJobRequest,
    Backend,
    Capabilities,
    FetchedArtifact,
    ImageJobRequest,
    JobState,
    JobStatus,
    MeshJobRequest,
    ModeResult,
    ModeSwitch,
    SpeechJobRequest,
    SubmittedJob,
)
from forge.errors import ErrorCode, ForgeError
from forge.reference_images import media_type_of
from forge.script_modules import model_registry

COMFY_URL_CONFIG_KEY = "FORGE_COMFY_URL"
MAX_ARTIFACT_BYTES_CONFIG_KEY = "FORGE_MAX_ARTIFACT_BYTES"
DEFAULT_MAX_ARTIFACT_BYTES = 256 * 1024 * 1024
ALLOWED_URL_SCHEMES = frozenset({"http", "https"})
REQUEST_TIMEOUT_SECONDS = 30
MAX_JSON_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_ERROR_DETAIL_BYTES = 2000
MAX_FAILURE_SUMMARY_CHARS = 2000
OUTPUT_FILENAME_PREFIX = "forge/image/image"
OUTPUT_FILE_TYPE = "output"
UPLOAD_FIELD_NAME = "image"

# ComfyUI queue entries are lists [number, prompt_id, ...].
QUEUE_ENTRY_PROMPT_ID_INDEX = 1
# ComfyUI status messages are lists [kind, payload].
MESSAGE_KIND_INDEX = 0
MESSAGE_PAYLOAD_INDEX = 1
EXECUTION_ERROR_MESSAGE_KIND = "execution_error"

HISTORY_STATUS_TO_JOB_STATE = {
    "success": JobState.SUCCEEDED,
    "error": JobState.FAILED,
}
_FILENAME_UNSAFE_CHARACTERS = str.maketrans({'"': "_", "\r": "_", "\n": "_"})


class ComfyUiBackend(Backend):
    name = "comfyui"

    def __init__(self, base_url: str, max_artifact_bytes: int):
        self._http = _ComfyHttp(base_url)
        self._max_artifact_bytes = max_artifact_bytes

    @classmethod
    def from_config(cls, config: Mapping[str, str]) -> ComfyUiBackend:
        return cls(
            base_url=_validated_base_url(config.get(COMFY_URL_CONFIG_KEY)),
            max_artifact_bytes=_configured_max_artifact_bytes(config),
        )

    def capabilities(self) -> Capabilities:
        system_stats = _require_mapping(self._http.get_json("/system_stats"), "system_stats reply")
        return Capabilities(
            backend_version=_comfyui_version(system_stats),
            mode_supported=False,
            max_artifact_bytes=self._max_artifact_bytes,
            models=models.image_models(),
        )

    def submit(self, request: ImageJobRequest | AudioJobRequest | MeshJobRequest | SpeechJobRequest) -> SubmittedJob:
        if isinstance(request, AudioJobRequest):
            graph = comfyui_audio.build_audio_graph(request)
        elif isinstance(request, SpeechJobRequest):
            graph = comfyui_speech.build_speech_graph(request)
        elif isinstance(request, MeshJobRequest):
            graph = comfyui_mesh.build_mesh_graph(request, self._upload_reference_image(request.reference_image))
        else:
            uploaded_names = tuple(self._upload_reference_image(path) for path in request.reference_images)
            graph = _build_graph(request, uploaded_names)
        reply = self._http.post_json("/prompt", {"prompt": graph}, ErrorCode.SUBMIT_REJECTED)
        job_id = _require_text(_require_mapping(reply, "submit reply"), "prompt_id")
        return SubmittedJob(job_id=job_id, state=JobState.ACCEPTED)

    def job_status(self, job_id: str) -> JobStatus:
        queue = _queue_snapshot(self._http.get_json("/queue"))
        history_entry = self._read_history_entry(job_id)
        state = classify_job_state(job_id, history_entry, queue)
        if state is None:
            raise ForgeError(ErrorCode.JOB_NOT_FOUND, f"ComfyUI has no job '{job_id}'", {"job_id": job_id})
        return JobStatus(
            job_id=job_id,
            state=state,
            artifacts=_artifact_refs(history_entry) if history_entry is not None else (),
            failure_summary=_failure_summary(history_entry) if history_entry is not None else None,
        )

    def fetch_artifact(
        self, job_id: str, artifact_id: str, request: ArtifactFetchRequest
    ) -> FetchedArtifact:
        artifact = self._find_artifact(job_id, artifact_id)
        subfolder, filename = posixpath.split(artifact.artifact_id)
        query = urllib.parse.urlencode({"filename": filename, "subfolder": subfolder, "type": OUTPUT_FILE_TYPE})
        with self._http.open_stream(f"/view?{query}", ErrorCode.ARTIFACT_NOT_FOUND) as response:
            try:
                return artifacts.write_bounded_artifact(
                    response,
                    request,
                    max_bytes=self._max_artifact_bytes,
                    declared_size=_declared_size(response),
                    media_type=artifact.media_type,
                )
            except IncompleteRead as failure:
                raise ForgeError(
                    ErrorCode.ARTIFACT_TRUNCATED,
                    "ComfyUI closed the artifact stream before its declared length",
                    {"received_bytes": len(failure.partial)},
                ) from failure
            except OSError as failure:
                raise _transport_failure(failure) from failure

    def mode_status(self) -> ModeResult:
        return ModeResult.unsupported()

    def mode_set(
        self, switch: ModeSwitch, pair: str | None = None, allow_candidate: bool = False
    ) -> ModeResult:
        return ModeResult.unsupported()

    def _find_artifact(self, job_id: str, artifact_id: str) -> ArtifactRef:
        job_artifacts = self.job_status(job_id).artifacts
        for artifact in job_artifacts:
            if artifact.artifact_id == artifact_id:
                return artifact
        raise ForgeError(
            ErrorCode.ARTIFACT_NOT_FOUND,
            f"job '{job_id}' has no artifact '{artifact_id}'",
            {"available": [artifact.artifact_id for artifact in job_artifacts]},
        )

    def _read_history_entry(self, job_id: str) -> Mapping[str, Any] | None:
        reply = self._http.get_json(f"/history/{urllib.parse.quote(job_id, safe='')}")
        entry = _require_mapping(reply, "history reply").get(job_id)
        return None if entry is None else _require_mapping(entry, "history entry")

    def _upload_reference_image(self, image_path: Path) -> str:
        try:
            content = image_path.read_bytes()
        except OSError as failure:
            raise ForgeError(
                ErrorCode.REFERENCE_UNREADABLE,
                f"cannot read reference image {image_path}: {failure.strerror or failure}",
                {"path": str(image_path)},
            ) from failure
        body = _encode_file_upload(UPLOAD_FIELD_NAME, image_path.name, media_type_of(image_path), content)
        stored = _require_mapping(
            self._http.post_multipart("/upload/image", body, ErrorCode.SUBMIT_REJECTED), "upload reply"
        )
        return posixpath.join(stored.get("subfolder") or "", _require_text(stored, "name"))


def classify_job_state(
    job_id: str, history_entry: Mapping[str, Any] | None, queue: QueueSnapshot
) -> JobState | None:
    """The one place where ComfyUI's job states become JobState; None means ComfyUI has no such job."""
    if history_entry is not None:
        status = history_entry.get("status")
        status_name = status.get("status_str") if isinstance(status, Mapping) else None
        if status_name not in HISTORY_STATUS_TO_JOB_STATE:
            raise _bad_response(f"unrecognised ComfyUI job status {status_name!r}")
        return HISTORY_STATUS_TO_JOB_STATE[status_name]
    if job_id in queue.running_ids:
        return JobState.RUNNING
    if job_id in queue.pending_ids:
        return JobState.ACCEPTED
    return None


@dataclass(frozen=True)
class QueueSnapshot:
    running_ids: frozenset[str]
    pending_ids: frozenset[str]


@dataclass(frozen=True)
class _MultipartBody:
    content_type: str
    payload: bytes


class _RefuseRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect could steer the client to an origin the operator never configured."""

    def redirect_request(self, request, response_file, code, message, headers, new_url):
        return None


class _ComfyHttp:
    def __init__(self, base_url: str):
        self._base_url = base_url
        # The proxy handler is empty so loopback and LAN requests never go through a proxy.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _RefuseRedirects)

    def get_json(self, path: str) -> Any:
        return self._send_json(urllib.request.Request(self._base_url + path), ErrorCode.BACKEND_BAD_RESPONSE)

    def post_json(self, path: str, payload: Mapping[str, Any], client_error_code: ErrorCode) -> Any:
        request = urllib.request.Request(
            self._base_url + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        return self._send_json(request, client_error_code)

    def post_multipart(self, path: str, body: _MultipartBody, client_error_code: ErrorCode) -> Any:
        request = urllib.request.Request(
            self._base_url + path, data=body.payload, headers={"Content-Type": body.content_type}
        )
        return self._send_json(request, client_error_code)

    @contextmanager
    def open_stream(self, path: str, client_error_code: ErrorCode) -> Iterator[Any]:
        with self._open(urllib.request.Request(self._base_url + path), client_error_code) as response:
            yield response

    def _send_json(self, request: urllib.request.Request, client_error_code: ErrorCode) -> Any:
        try:
            with self._open(request, client_error_code) as response:
                body = response.read(MAX_JSON_RESPONSE_BYTES + 1)
        except (OSError, HTTPException) as failure:
            raise _transport_failure(failure) from failure
        if len(body) > MAX_JSON_RESPONSE_BYTES:
            raise _bad_response(f"reply to {request.full_url} exceeds {MAX_JSON_RESPONSE_BYTES} bytes")
        try:
            return json.loads(body)
        except ValueError as failure:
            raise _bad_response(f"reply to {request.full_url} is not JSON") from failure

    def _open(self, request: urllib.request.Request, client_error_code: ErrorCode) -> Any:
        try:
            return self._opener.open(request, timeout=REQUEST_TIMEOUT_SECONDS)
        except urllib.error.HTTPError as failure:
            raise _status_failure(failure, client_error_code) from failure
        except (OSError, HTTPException) as failure:
            raise _transport_failure(failure) from failure


def _validated_base_url(configured_url: str | None) -> str:
    parsed = urllib.parse.urlsplit(configured_url or "")
    if parsed.scheme not in ALLOWED_URL_SCHEMES or not parsed.hostname:
        raise ForgeError(
            ErrorCode.INVALID_CONFIGURATION,
            f"{COMFY_URL_CONFIG_KEY} must be an http or https URL with a host",
        )
    if parsed.username or parsed.password:
        raise ForgeError(
            ErrorCode.INVALID_CONFIGURATION, f"{COMFY_URL_CONFIG_KEY} must not carry credentials"
        )
    return (configured_url or "").rstrip("/")


def _configured_max_artifact_bytes(config: Mapping[str, str]) -> int:
    configured = config.get(MAX_ARTIFACT_BYTES_CONFIG_KEY)
    if not configured:
        return DEFAULT_MAX_ARTIFACT_BYTES
    try:
        max_bytes = int(configured)
    except ValueError:
        max_bytes = 0
    if max_bytes <= 0:
        raise ForgeError(
            ErrorCode.INVALID_CONFIGURATION,
            f"{MAX_ARTIFACT_BYTES_CONFIG_KEY} must be a positive integer",
        )
    return max_bytes


def _build_graph(request: ImageJobRequest, uploaded_names: tuple[str, ...]) -> dict[str, Any]:
    profile = models.load_profile(request.model)
    overrides: dict[str, Any] = {
        "width": request.width,
        "height": request.height,
        "steps": request.steps,
        "guidance": request.guidance,
        "lora": request.lora,
    }
    if uploaded_names:
        overrides["ref_images"] = list(uploaded_names)
    with models.registry_failures_as_forge_errors():
        return model_registry.build(
            profile, request.prompt, request.seed, OUTPUT_FILENAME_PREFIX, overrides, quant=request.quant
        )


def _encode_file_upload(field_name: str, filename: str, media_type: str, content: bytes) -> _MultipartBody:
    boundary = uuid.uuid4().hex
    safe_filename = filename.translate(_FILENAME_UNSAFE_CHARACTERS)
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field_name}"; filename="{safe_filename}"\r\n'
        f"Content-Type: {media_type}\r\n\r\n"
    ).encode("utf-8")
    tail = f"\r\n--{boundary}--\r\n".encode("utf-8")
    return _MultipartBody(content_type=f"multipart/form-data; boundary={boundary}", payload=head + content + tail)


def _queue_snapshot(reply: Any) -> QueueSnapshot:
    queue = _require_mapping(reply, "queue reply")
    return QueueSnapshot(
        running_ids=_queued_prompt_ids(queue.get("queue_running", [])),
        pending_ids=_queued_prompt_ids(queue.get("queue_pending", [])),
    )


def _queued_prompt_ids(entries: Any) -> frozenset[str]:
    if not isinstance(entries, list):
        raise _bad_response("queue section is not a list")
    prompt_ids = set()
    for entry in entries:
        if not isinstance(entry, list) or len(entry) <= QUEUE_ENTRY_PROMPT_ID_INDEX:
            raise _bad_response("queue entry has no prompt id")
        prompt_ids.add(str(entry[QUEUE_ENTRY_PROMPT_ID_INDEX]))
    return frozenset(prompt_ids)


def _artifact_refs(history_entry: Mapping[str, Any]) -> tuple[ArtifactRef, ...]:
    refs = []
    for node_output in (history_entry.get("outputs") or {}).values():
        if not isinstance(node_output, Mapping):
            continue
        for output_items in node_output.values():
            if not isinstance(output_items, list):
                continue
            for item in output_items:
                if not _is_output_file(item):
                    continue
                artifact_id = posixpath.join(item.get("subfolder") or "", item["filename"])
                refs.append(
                    ArtifactRef(
                        artifact_id=artifact_id,
                        filename=item["filename"],
                        media_type=artifacts.media_type_of_file(item["filename"]),
                    )
                )
    return tuple(refs)


def _is_output_file(item: Any) -> bool:
    return (
        isinstance(item, Mapping)
        and isinstance(item.get("filename"), str)
        and item.get("type", OUTPUT_FILE_TYPE) == OUTPUT_FILE_TYPE
    )


def _failure_summary(history_entry: Mapping[str, Any]) -> str | None:
    status = history_entry.get("status")
    messages = status.get("messages") if isinstance(status, Mapping) else None
    for message in messages if isinstance(messages, list) else []:
        if not isinstance(message, list) or len(message) <= MESSAGE_PAYLOAD_INDEX:
            continue
        payload = message[MESSAGE_PAYLOAD_INDEX]
        if message[MESSAGE_KIND_INDEX] == EXECUTION_ERROR_MESSAGE_KIND and isinstance(payload, Mapping):
            return str(payload.get("exception_message", ""))[:MAX_FAILURE_SUMMARY_CHARS] or None
    return None


def _comfyui_version(system_stats: Mapping[str, Any]) -> str | None:
    system = system_stats.get("system")
    version = system.get("comfyui_version") if isinstance(system, Mapping) else None
    return version if isinstance(version, str) else None


def _declared_size(response: Any) -> int | None:
    declared = response.headers.get("Content-Length")
    if declared is None:
        return None
    try:
        return int(declared)
    except ValueError as failure:
        raise _bad_response("Content-Length is not an integer") from failure


def _require_mapping(value: Any, description: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise _bad_response(f"{description} is not a JSON object")
    return value


def _require_text(mapping: Mapping[str, Any], key: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value:
        raise _bad_response(f"reply has no '{key}'")
    return value


def _bad_response(message: str) -> ForgeError:
    return ForgeError(ErrorCode.BACKEND_BAD_RESPONSE, f"ComfyUI sent an unusable reply: {message}")


def _status_failure(failure: urllib.error.HTTPError, client_error_code: ErrorCode) -> ForgeError:
    is_client_error = 400 <= failure.code < 500
    try:
        backend_message = failure.read(MAX_ERROR_DETAIL_BYTES).decode("utf-8", errors="replace")
    except OSError:
        backend_message = ""
    return ForgeError(
        client_error_code if is_client_error else ErrorCode.BACKEND_BAD_RESPONSE,
        f"ComfyUI answered HTTP {failure.code}",
        {"status": failure.code, "backend_message": backend_message},
    )


def _transport_failure(failure: OSError | HTTPException) -> ForgeError:
    if isinstance(failure, OSError):
        reason = getattr(failure, "reason", None) or failure.strerror or failure
        return ForgeError(ErrorCode.BACKEND_UNREACHABLE, f"cannot reach ComfyUI: {reason}")
    return _bad_response(type(failure).__name__)
