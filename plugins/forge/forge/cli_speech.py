"""The `speech` command: submit one text-to-speech job."""
from __future__ import annotations

import argparse
from typing import Any

from forge import licences, speech_requests
from forge.cli_arguments import add_command, non_empty_text, seed
from forge.commands import CommandContext, stored_job_fields


def register(command_parsers: Any) -> None:
    speech_parser = add_command(command_parsers, "speech", "speech", run_speech)
    speech_parser.add_argument("--text", required=True, type=non_empty_text, help="the line to speak")
    speech_parser.add_argument("--seed", required=True, type=seed)
    speech_parser.add_argument("--voice", help="a voice that the model lists (default: its first voice)")
    speech_parser.add_argument(
        "--model", default=speech_requests.DEFAULT_SPEECH_MODEL, help="speech model profile name (default: ming-3.0-tts-0.5b)"
    )
    speech_parser.add_argument("--quant", help="quantization name (default: the profile default)")
    speech_parser.add_argument(
        "--commercial-safe",
        action="store_true",
        help="refuse a model whose weights or outputs are not cleared for commercial use",
    )
    speech_parser.add_argument(
        "--allow-non-commercial",
        action="store_true",
        help="run a model whose licence is not cleared for commercial use, for non-commercial purposes",
    )


def run_speech(context: CommandContext, parsed_arguments: argparse.Namespace) -> dict[str, Any]:
    model = speech_requests.resolve_speech_model(parsed_arguments.model, parsed_arguments.quant)
    record = licences.licence_for_model(model.name)
    clearance = licences.assess_clearance(
        record,
        commercial_safe_requested=parsed_arguments.commercial_safe,
        non_commercial_opt_in=parsed_arguments.allow_non_commercial,
    )
    licences.require_clearance(model.name, record, clearance)

    request = speech_requests.build_speech_request(model, parsed_arguments.text, parsed_arguments.seed, parsed_arguments.voice)
    submitted = context.backend.submit(request)
    return {
        "job_id": submitted.job_id,
        "state": submitted.state,
        **stored_job_fields(submitted),
        "model": model.name,
        "quant": model.quant,
        "voice": request.voice,
        "seed": parsed_arguments.seed,
        "licence": licences.licence_result(record, non_commercial_opt_in=parsed_arguments.allow_non_commercial),
    }
