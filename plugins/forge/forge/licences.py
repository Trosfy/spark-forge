"""Licence metadata for every model profile, and the rule that gates a run on it.

The data lives in licences.json beside this module, keyed by profile name. A profile whose
weights licence does not allow commercial use runs only when the caller opts in, and is
refused when the caller asks for commercial-safe output.
"""
from __future__ import annotations

import enum
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from forge.errors import ErrorCode, ForgeError

LICENCE_FILE = Path(__file__).resolve().with_name("licences.json")


@dataclass(frozen=True)
class LicenceRecord:
    weights_licence: str
    source: str | None
    weights_commercial_use: bool
    outputs_commercial_use: bool
    outputs_note: str
    verified: bool
    verified_on: str | None

    @property
    def commercially_usable(self) -> bool:
        return self.weights_commercial_use and self.outputs_commercial_use


class LicenceClearance(enum.Enum):
    CLEARED = "cleared"
    NON_COMMERCIAL_OPT_IN_REQUIRED = "non_commercial_opt_in_required"
    COMMERCIAL_USE_REFUSED = "commercial_use_refused"


def load_licence_records(path: Path = LICENCE_FILE) -> Mapping[str, LicenceRecord]:
    with open(path, encoding="utf-8") as licence_file:
        stored_records = json.load(licence_file)
    return {model_name: LicenceRecord(**stored) for model_name, stored in stored_records.items()}


def licence_for_model(model_name: str, records: Mapping[str, LicenceRecord] | None = None) -> LicenceRecord:
    records = load_licence_records() if records is None else records
    if model_name not in records:
        raise ForgeError(
            ErrorCode.LICENCE_UNRECORDED,
            f"no licence record for model '{model_name}'; it cannot be run until one is added",
            {"model": model_name},
        )
    return records[model_name]


def assess_clearance(
    record: LicenceRecord, *, commercial_safe_requested: bool, non_commercial_opt_in: bool
) -> LicenceClearance:
    if commercial_safe_requested and not record.commercially_usable:
        return LicenceClearance.COMMERCIAL_USE_REFUSED
    if not record.weights_commercial_use and not non_commercial_opt_in:
        return LicenceClearance.NON_COMMERCIAL_OPT_IN_REQUIRED
    return LicenceClearance.CLEARED


def require_clearance(model_name: str, record: LicenceRecord, clearance: LicenceClearance) -> None:
    details = {"model": model_name, "licence": asdict(record)}
    if clearance is LicenceClearance.COMMERCIAL_USE_REFUSED:
        raise ForgeError(
            ErrorCode.COMMERCIAL_USE_REFUSED,
            f"commercial-safe output was requested but model '{model_name}' is not cleared for "
            "commercial use of its weights and outputs",
            details,
        )
    if clearance is LicenceClearance.NON_COMMERCIAL_OPT_IN_REQUIRED:
        raise ForgeError(
            ErrorCode.NON_COMMERCIAL_OPT_IN_REQUIRED,
            f"model '{model_name}' is not licensed for commercial use of its weights; pass "
            "--allow-non-commercial to run it for non-commercial purposes, or choose another model",
            details,
        )


def licence_result(record: LicenceRecord, *, non_commercial_opt_in: bool) -> dict[str, Any]:
    return {**asdict(record), "non_commercial_opt_in": non_commercial_opt_in}
