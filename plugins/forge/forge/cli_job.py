"""The `job` commands: read a job and cancel it."""
from __future__ import annotations

from typing import Any

from forge import commands
from forge.cli_arguments import add_command, non_empty_text


def register(command_parsers: Any) -> None:
    job_parser = command_parsers.add_parser("job", add_help=False, allow_abbrev=False)
    job_commands = job_parser.add_subparsers(dest="job_command", required=True, metavar="COMMAND")
    status_parser = add_command(job_commands, "status", "job status", commands.run_job_status)
    status_parser.add_argument("--job-id", required=True, type=non_empty_text)
    cancel_parser = add_command(job_commands, "cancel", "job cancel", commands.run_job_cancel)
    cancel_parser.add_argument("--job-id", required=True, type=non_empty_text)
