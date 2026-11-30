"""Bounded, verified artifact writes shared by every backend."""
from __future__ import annotations

import hashlib
import mimetypes
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from forge.backend import ArtifactFetchRequest, FetchedArtifact
from forge.errors import ErrorCode, ForgeError

CHUNK_BYTES = 64 * 1024
TEMPORARY_FILE_PREFIX = ".forge-artifact-"
UNKNOWN_MEDIA_TYPE = "application/octet-stream"
# The standard library names some of these types only in newer Python versions, so a type that must read the same
# everywhere is fixed here.
FIXED_MEDIA_TYPES = {".glb": UNKNOWN_MEDIA_TYPE}


@dataclass(frozen=True)
class _CopiedBytes:
    size_bytes: int
    sha256: str


def media_type_of_file(filename: str) -> str:
    """The media type of an artifact from its file name; a GLB model file is a plain binary file."""
    fixed_type = FIXED_MEDIA_TYPES.get(os.path.splitext(filename)[1].lower())
    return fixed_type or mimetypes.guess_type(filename)[0] or UNKNOWN_MEDIA_TYPE


def write_bounded_artifact(
    source: BinaryIO,
    request: ArtifactFetchRequest,
    *,
    max_bytes: int,
    declared_size: int | None,
    media_type: str,
) -> FetchedArtifact:
    """Stream source to request.destination through a temporary file and an atomic rename.

    Raises ARTIFACT_TOO_LARGE past max_bytes, ARTIFACT_TRUNCATED when fewer bytes arrive than
    declared_size, and DIGEST_MISMATCH when request.expected_sha256 differs from the received
    bytes. On any failure the destination is untouched and no temporary file remains.
    """
    destination = request.destination
    _require_writable_destination(request)
    if declared_size is not None and declared_size > max_bytes:
        raise _too_large(max_bytes, declared_size)

    temporary_path = _create_temporary_file(destination.parent)
    try:
        copied = _copy_bounded(source, temporary_path, max_bytes)
        if declared_size is not None and copied.size_bytes != declared_size:
            raise ForgeError(
                ErrorCode.ARTIFACT_TRUNCATED,
                f"received {copied.size_bytes} bytes but the backend declared {declared_size}",
                {"received_bytes": copied.size_bytes, "declared_bytes": declared_size},
            )
        _verify_digest(request.expected_sha256, copied.sha256)
        _require_writable_destination(request)
        _publish(temporary_path, destination)
    except BaseException:
        _discard(temporary_path)
        raise
    return FetchedArtifact(
        destination=destination,
        size_bytes=copied.size_bytes,
        sha256=copied.sha256,
        media_type=media_type,
        digest_verified=request.expected_sha256 is not None,
    )


def _require_writable_destination(request: ArtifactFetchRequest) -> None:
    destination = request.destination
    if not destination.parent.is_dir():
        raise ForgeError(
            ErrorCode.DESTINATION_UNWRITABLE,
            f"destination directory does not exist: {destination.parent}",
            {"destination": str(destination)},
        )
    if destination.is_dir():
        raise ForgeError(
            ErrorCode.DESTINATION_UNWRITABLE,
            f"destination is a directory: {destination}",
            {"destination": str(destination)},
        )
    if os.path.lexists(destination) and not request.overwrite:
        raise ForgeError(
            ErrorCode.DESTINATION_EXISTS,
            f"destination already exists: {destination}; pass --overwrite to replace it",
            {"destination": str(destination)},
        )


def _create_temporary_file(directory: Path) -> Path:
    try:
        descriptor, temporary_name = tempfile.mkstemp(dir=directory, prefix=TEMPORARY_FILE_PREFIX)
    except OSError as failure:
        raise _unwritable(directory, failure) from failure
    os.close(descriptor)
    return Path(temporary_name)


def _copy_bounded(source: BinaryIO, temporary_path: Path, max_bytes: int) -> _CopiedBytes:
    digest = hashlib.sha256()
    received_bytes = 0
    with open(temporary_path, "wb") as sink:
        while True:
            chunk = source.read(CHUNK_BYTES)
            if not chunk:
                break
            received_bytes += len(chunk)
            if received_bytes > max_bytes:
                raise _too_large(max_bytes, None)
            digest.update(chunk)
            try:
                sink.write(chunk)
            except OSError as failure:
                raise _unwritable(temporary_path.parent, failure) from failure
    return _CopiedBytes(size_bytes=received_bytes, sha256=digest.hexdigest())


def _verify_digest(expected_sha256: str | None, actual_sha256: str) -> None:
    if expected_sha256 is not None and expected_sha256.lower() != actual_sha256:
        raise ForgeError(
            ErrorCode.DIGEST_MISMATCH,
            "the artifact's SHA-256 differs from the expected digest",
            {"expected_sha256": expected_sha256.lower(), "actual_sha256": actual_sha256},
        )


def _publish(temporary_path: Path, destination: Path) -> None:
    try:
        os.replace(temporary_path, destination)
    except OSError as failure:
        raise _unwritable(destination, failure) from failure


def _discard(temporary_path: Path) -> None:
    try:
        os.unlink(temporary_path)
    except FileNotFoundError:
        pass


def _too_large(max_bytes: int, declared_size: int | None) -> ForgeError:
    return ForgeError(
        ErrorCode.ARTIFACT_TOO_LARGE,
        f"the artifact exceeds the {max_bytes}-byte limit",
        {"max_bytes": max_bytes, "declared_bytes": declared_size},
    )


def _unwritable(location: Path, failure: OSError) -> ForgeError:
    return ForgeError(
        ErrorCode.DESTINATION_UNWRITABLE,
        f"cannot write under {location}: {failure.strerror or failure}",
        {"location": str(location)},
    )
