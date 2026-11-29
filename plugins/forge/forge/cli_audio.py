"""The `audio` command: submit one text-to-audio job."""
from __future__ import annotations

import argparse
from typing import Any

from forge import audio_requests, licences
from forge.cli_arguments import add_command, non_empty_text, positive_number, seed
from forge.commands import CommandContext, stored_job_fields


def register(command_parsers: Any) -> None:
    audio_parser = add_command(command_parsers, "audio", "audio", run_audio)
    audio_parser.add_argument("--prompt", required=True, type=non_empty_text, help="style, genre, mood or sound")
    audio_parser.add_argument("--seed", required=True, type=seed)
    audio_parser.add_argument("--model", required=True, help="audio model profile name")
    audio_parser.add_argument("--quant", help="quantization name (default: the profile default)")
    audio_parser.add_argument("--lyrics", help="lyrics text; models without a lyrics slot refuse it")
    audio_parser.add_argument("--duration", type=positive_number, help="length in seconds; the model lists its own")
    audio_parser.add_argument(
        "--commercial-safe",
        action="store_true",
        help="refuse a model whose weights or outputs are not cleared for commercial use",
    )
    audio_parser.add_argument(
        "--allow-non-commercial",
        action="store_true",
        help="run a model whose licence is not cleared for commercial use, for non-commercial purposes",
    )


def run_audio(context: CommandContext, parsed_arguments: argparse.Namespace) -> dict[str, Any]:
    model = audio_requests.resolve_audio_model(parsed_arguments.model, parsed_arguments.quant)
    record = licences.licence_for_model(model.name)
    clearance = licences.assess_clearance(
        record,
        commercial_safe_requested=parsed_arguments.commercial_safe,
        non_commercial_opt_in=parsed_arguments.allow_non_commercial,
    )
    licences.require_clearance(model.name, record, clearance)

    request = audio_requests.build_audio_request(
        model, parsed_arguments.prompt, parsed_arguments.seed, parsed_arguments.lyrics, parsed_arguments.duration
    )
    submitted = context.backend.submit(request)
    return {
        "job_id": submitted.job_id,
        "state": submitted.state,
        **stored_job_fields(submitted),
        "model": model.name,
        "quant": model.quant,
        "seed": parsed_arguments.seed,
        "duration_seconds": request.duration_seconds,
        "licence": licences.licence_result(record, non_commercial_opt_in=parsed_arguments.allow_non_commercial),
    }
