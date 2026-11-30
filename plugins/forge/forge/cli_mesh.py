"""The `mesh` command: submit one image-to-3D job."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from forge import licences, mesh_requests
from forge.cli_arguments import add_command, non_empty_text, seed
from forge.commands import CommandContext, stored_job_fields


def register(command_parsers: Any) -> None:
    mesh_parser = add_command(command_parsers, "mesh", "mesh", run_mesh)
    mesh_parser.add_argument("--image", required=True, type=non_empty_text, help="the picture to turn into a 3D model")
    mesh_parser.add_argument("--seed", required=True, type=seed)
    mesh_parser.add_argument(
        "--model", default=mesh_requests.DEFAULT_MESH_MODEL, help="image-to-3D model profile name (default: trellis-2)"
    )
    mesh_parser.add_argument("--quant", help="quantization name (default: the profile default)")
    mesh_parser.add_argument(
        "--commercial-safe",
        action="store_true",
        help="refuse a model whose weights or outputs are not cleared for commercial use",
    )
    mesh_parser.add_argument(
        "--allow-non-commercial",
        action="store_true",
        help="run a model whose licence is not cleared for commercial use, for non-commercial purposes",
    )


def run_mesh(context: CommandContext, parsed_arguments: argparse.Namespace) -> dict[str, Any]:
    model = mesh_requests.resolve_mesh_model(parsed_arguments.model, parsed_arguments.quant)
    record = licences.licence_for_model(model.name)
    clearance = licences.assess_clearance(
        record,
        commercial_safe_requested=parsed_arguments.commercial_safe,
        non_commercial_opt_in=parsed_arguments.allow_non_commercial,
    )
    licences.require_clearance(model.name, record, clearance)

    request = mesh_requests.build_mesh_request(model, Path(parsed_arguments.image), parsed_arguments.seed)
    submitted = context.backend.submit(request)
    return {
        "job_id": submitted.job_id,
        "state": submitted.state,
        **stored_job_fields(submitted),
        "model": model.name,
        "quant": model.quant,
        "seed": parsed_arguments.seed,
        "licence": licences.licence_result(record, non_commercial_opt_in=parsed_arguments.allow_non_commercial),
    }
