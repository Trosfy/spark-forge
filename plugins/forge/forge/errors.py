"""Error codes and the exit-code table of the forge command line.

Every failure is a ForgeError carrying a stable ErrorCode. EXIT_CODE_BY_ERROR_CODE is the
only place that maps a code to a process exit code; each ExitCode member names one error
class:

  OK                   0  the command succeeded
  INTERNAL             1  a defect in forge itself
  USAGE                2  an argument is missing, malformed or names something unknown
  CONFIGURATION        3  the configuration is unreadable, invalid or names an unknown backend
  REFUSED              4  a licence rule refused the request
  UNSUPPORTED          5  the configured backend does not have the requested operation
  BACKEND_UNAVAILABLE  6  the backend could not be reached or did not answer in time
  BACKEND_ERROR        7  the backend answered with a rejection or a malformed reply
  ARTIFACT_INTEGRITY   8  a fetched artifact is too large, truncated or fails its digest
  LOCAL_IO             9  the destination path cannot be written
"""
from __future__ import annotations

import enum
from collections.abc import Mapping
from typing import Any


class ExitCode(enum.IntEnum):
    OK = 0
    INTERNAL = 1
    USAGE = 2
    CONFIGURATION = 3
    REFUSED = 4
    UNSUPPORTED = 5
    BACKEND_UNAVAILABLE = 6
    BACKEND_ERROR = 7
    ARTIFACT_INTEGRITY = 8
    LOCAL_IO = 9


class ErrorCode(str, enum.Enum):
    """Stable machine-readable failure codes; the stored spelling is the value."""

    INTERNAL_ERROR = "internal_error"
    INVALID_ARGUMENT = "invalid_argument"
    UNKNOWN_MODEL = "unknown_model"
    UNKNOWN_QUANT = "unknown_quant"
    MODEL_NOT_IMAGE = "model_not_image"
    REFERENCE_UNSUPPORTED = "reference_unsupported"
    REFERENCE_UNREADABLE = "reference_unreadable"
    UNKNOWN_BACKEND = "unknown_backend"
    INVALID_CONFIGURATION = "invalid_configuration"
    NON_COMMERCIAL_OPT_IN_REQUIRED = "non_commercial_opt_in_required"
    COMMERCIAL_USE_REFUSED = "commercial_use_refused"
    LICENCE_UNRECORDED = "licence_unrecorded"
    UNSUPPORTED = "unsupported"
    BACKEND_UNREACHABLE = "backend_unreachable"
    SUBMIT_REJECTED = "submit_rejected"
    JOB_NOT_FOUND = "job_not_found"
    ARTIFACT_NOT_FOUND = "artifact_not_found"
    BACKEND_BAD_RESPONSE = "backend_bad_response"
    ARTIFACT_TOO_LARGE = "artifact_too_large"
    ARTIFACT_TRUNCATED = "artifact_truncated"
    DIGEST_MISMATCH = "digest_mismatch"
    DESTINATION_EXISTS = "destination_exists"
    DESTINATION_UNWRITABLE = "destination_unwritable"


EXIT_CODE_BY_ERROR_CODE: Mapping[ErrorCode, ExitCode] = {
    ErrorCode.INTERNAL_ERROR: ExitCode.INTERNAL,
    ErrorCode.INVALID_ARGUMENT: ExitCode.USAGE,
    ErrorCode.UNKNOWN_MODEL: ExitCode.USAGE,
    ErrorCode.UNKNOWN_QUANT: ExitCode.USAGE,
    ErrorCode.MODEL_NOT_IMAGE: ExitCode.USAGE,
    ErrorCode.REFERENCE_UNSUPPORTED: ExitCode.USAGE,
    ErrorCode.REFERENCE_UNREADABLE: ExitCode.USAGE,
    ErrorCode.UNKNOWN_BACKEND: ExitCode.CONFIGURATION,
    ErrorCode.INVALID_CONFIGURATION: ExitCode.CONFIGURATION,
    ErrorCode.NON_COMMERCIAL_OPT_IN_REQUIRED: ExitCode.REFUSED,
    ErrorCode.COMMERCIAL_USE_REFUSED: ExitCode.REFUSED,
    ErrorCode.LICENCE_UNRECORDED: ExitCode.REFUSED,
    ErrorCode.UNSUPPORTED: ExitCode.UNSUPPORTED,
    ErrorCode.BACKEND_UNREACHABLE: ExitCode.BACKEND_UNAVAILABLE,
    ErrorCode.SUBMIT_REJECTED: ExitCode.BACKEND_ERROR,
    ErrorCode.JOB_NOT_FOUND: ExitCode.BACKEND_ERROR,
    ErrorCode.ARTIFACT_NOT_FOUND: ExitCode.BACKEND_ERROR,
    ErrorCode.BACKEND_BAD_RESPONSE: ExitCode.BACKEND_ERROR,
    ErrorCode.ARTIFACT_TOO_LARGE: ExitCode.ARTIFACT_INTEGRITY,
    ErrorCode.ARTIFACT_TRUNCATED: ExitCode.ARTIFACT_INTEGRITY,
    ErrorCode.DIGEST_MISMATCH: ExitCode.ARTIFACT_INTEGRITY,
    ErrorCode.DESTINATION_EXISTS: ExitCode.LOCAL_IO,
    ErrorCode.DESTINATION_UNWRITABLE: ExitCode.LOCAL_IO,
}


class ForgeError(Exception):
    """A failure the command line reports as a JSON error object."""

    def __init__(self, code: ErrorCode, message: str, details: Mapping[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = dict(details or {})

    @property
    def exit_code(self) -> ExitCode:
        return EXIT_CODE_BY_ERROR_CODE[self.code]
