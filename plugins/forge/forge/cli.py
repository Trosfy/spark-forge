"""The forge command line.

Every command prints exactly one JSON object on stdout and nothing else; diagnostics go to
stderr. On success the object is {"schema_version", "ok": true, "command", "backend",
"result"}. On failure it is {"schema_version", "ok": false, "command", "error": {"code",
"message", "details"?}} and the process exits with the code errors.EXIT_CODE_BY_ERROR_CODE
gives for that error code.

No argument names a backend or a URL: configuration alone selects the backend.
"""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import math
import re
import sys
import traceback
from collections.abc import Sequence
from typing import Any, NoReturn, TextIO

from forge import commands
from forge.backend import ModeSwitch
from forge.configuration import load_configuration, select_backend
from forge.errors import ErrorCode, ExitCode, ForgeError

OUTPUT_SCHEMA_VERSION = 1
MAX_SEED = 2**64 - 1
SHA256_HEX_PATTERN = re.compile(r"[0-9a-fA-F]{64}")


class _JsonArgumentParser(argparse.ArgumentParser):
    """Reports a bad command line as a ForgeError instead of printing usage and exiting."""

    def error(self, message: str) -> NoReturn:
        raise ForgeError(ErrorCode.INVALID_ARGUMENT, message, {"help": self.format_help().strip()})


def main(argv: Sequence[str] | None = None, stdout: TextIO | None = None, stderr: TextIO | None = None) -> int:
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    command_name = None
    try:
        parsed_arguments = build_parser().parse_args(argv)
        command_name = parsed_arguments.command_name
        config = load_configuration()
        backend = select_backend(config)
        result = parsed_arguments.handler(commands.CommandContext(backend, config), parsed_arguments)
        output = json.dumps(_success_document(command_name, backend.name, result))
        exit_code = ExitCode.OK
    except ForgeError as failure:
        output = json.dumps(_failure_document(command_name, failure))
        exit_code = failure.exit_code
    except Exception:
        traceback.print_exc(file=stderr)
        internal_failure = ForgeError(ErrorCode.INTERNAL_ERROR, "forge hit an internal error; see stderr")
        output = json.dumps(_failure_document(command_name, internal_failure))
        exit_code = internal_failure.exit_code
    stdout.write(output + "\n")
    stdout.flush()
    return int(exit_code)


def build_parser() -> argparse.ArgumentParser:
    parser = _JsonArgumentParser(
        prog="forge", description="Generate media through the configured backend.", add_help=False, allow_abbrev=False
    )
    command_parsers = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    _add_capabilities_command(command_parsers)
    _add_image_command(command_parsers)
    _add_job_commands(command_parsers)
    _add_artifact_commands(command_parsers)
    _add_mode_commands(command_parsers)
    _register_command_modules(command_parsers)
    return parser


COMMAND_MODULES = ("forge.cli_mode", "forge.cli_job", "forge.cli_audio")


def _register_command_modules(command_parsers: Any) -> None:
    """Let each command module that exists add its commands through its register(command_parsers) function."""
    for module_name in COMMAND_MODULES:
        if importlib.util.find_spec(module_name) is not None:
            importlib.import_module(module_name).register(command_parsers)


def _add_command(command_parsers: Any, name: str, command_name: str, handler: Any) -> argparse.ArgumentParser:
    command_parser = command_parsers.add_parser(name, add_help=False, allow_abbrev=False)
    command_parser.set_defaults(handler=handler, command_name=command_name)
    return command_parser


def _add_capabilities_command(command_parsers: Any) -> None:
    _add_command(command_parsers, "capabilities", "capabilities", commands.run_capabilities)


def _add_image_command(command_parsers: Any) -> None:
    image_parser = _add_command(command_parsers, "image", "image", commands.run_image)
    image_parser.add_argument("--prompt", required=True, type=_non_empty_text)
    image_parser.add_argument("--seed", required=True, type=_seed)
    image_parser.add_argument("--model", help="model profile name (default: FORGE_MODEL)")
    image_parser.add_argument("--quant", help="quantization name (default: FORGE_QUANT or the profile default)")
    image_parser.add_argument("--width", type=_positive_integer)
    image_parser.add_argument("--height", type=_positive_integer)
    image_parser.add_argument("--steps", type=_positive_integer)
    image_parser.add_argument("--guidance", type=_positive_number)
    image_parser.add_argument("--lora", help="LoRA filename known to the backend")
    image_parser.add_argument(
        "--ref", dest="reference", action="append", metavar="PATH", help="reference image; repeatable"
    )
    image_parser.add_argument(
        "--commercial-safe",
        action="store_true",
        help="refuse a model whose weights or outputs are not cleared for commercial use",
    )
    image_parser.add_argument(
        "--allow-non-commercial",
        action="store_true",
        help="run a model whose weights licence forbids commercial use, for non-commercial purposes",
    )


def _add_job_commands(command_parsers: Any) -> None:
    job_parser = command_parsers.add_parser("job", add_help=False, allow_abbrev=False)
    job_commands = job_parser.add_subparsers(dest="job_command", required=True, metavar="COMMAND")
    status_parser = _add_command(job_commands, "status", "job status", commands.run_job_status)
    status_parser.add_argument("--job-id", required=True, type=_non_empty_text)


def _add_artifact_commands(command_parsers: Any) -> None:
    artifact_parser = command_parsers.add_parser("artifact", add_help=False, allow_abbrev=False)
    artifact_commands = artifact_parser.add_subparsers(dest="artifact_command", required=True, metavar="COMMAND")
    get_parser = _add_command(artifact_commands, "get", "artifact get", commands.run_artifact_get)
    get_parser.add_argument("--job-id", required=True, type=_non_empty_text)
    get_parser.add_argument("--artifact-id", required=True, type=_non_empty_text)
    get_parser.add_argument("--destination", required=True, type=_non_empty_text, help="file path to write")
    get_parser.add_argument("--expected-sha256", type=_sha256_hex, help="refuse the artifact if its digest differs")
    get_parser.add_argument("--overwrite", action="store_true", help="replace an existing destination file")


def _add_mode_commands(command_parsers: Any) -> None:
    mode_parser = command_parsers.add_parser("mode", add_help=False, allow_abbrev=False)
    mode_commands = mode_parser.add_subparsers(dest="mode_command", required=True, metavar="COMMAND")
    _add_command(mode_commands, "status", "mode status", commands.run_mode_status)
    for switch in ModeSwitch:
        switch_parser = _add_command(mode_commands, switch.value, f"mode {switch.value}", commands.run_mode_set)
        switch_parser.set_defaults(switch=switch)


def _success_document(command_name: str, backend_name: str, result: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": OUTPUT_SCHEMA_VERSION,
        "ok": True,
        "command": command_name,
        "backend": backend_name,
        "result": result,
    }


def _failure_document(command_name: str | None, failure: ForgeError) -> dict[str, Any]:
    error: dict[str, Any] = {"code": failure.code.value, "message": failure.message}
    if failure.details:
        error["details"] = failure.details
    return {"schema_version": OUTPUT_SCHEMA_VERSION, "ok": False, "command": command_name, "error": error}


def _non_empty_text(text: str) -> str:
    if not text.strip():
        raise argparse.ArgumentTypeError("must not be empty")
    return text


def _integer(text: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from None


def _positive_integer(text: str) -> int:
    number = _integer(text)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def _positive_number(text: str) -> float:
    try:
        number = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None
    if not (math.isfinite(number) and number > 0):
        raise argparse.ArgumentTypeError("must be a finite number greater than zero")
    return number


def _seed(text: str) -> int:
    seed = _integer(text)
    if not 0 <= seed <= MAX_SEED:
        raise argparse.ArgumentTypeError(f"must be between 0 and {MAX_SEED}")
    return seed


def _sha256_hex(text: str) -> str:
    if not SHA256_HEX_PATTERN.fullmatch(text):
        raise argparse.ArgumentTypeError("must be 64 hexadecimal characters")
    return text.lower()
