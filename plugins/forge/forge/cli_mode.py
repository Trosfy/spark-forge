"""The `mode` commands: read the mode, turn it on with a model pair, turn it off."""
from __future__ import annotations

import argparse
from typing import Any

from forge import commands
from forge.backend import ModeSwitch
from forge.cli_arguments import add_command, non_negative_number


def register(command_parsers: Any) -> None:
    mode_parser = command_parsers.add_parser("mode", add_help=False, allow_abbrev=False)
    mode_commands = mode_parser.add_subparsers(dest="mode_command", required=True, metavar="COMMAND")
    add_command(mode_commands, "status", "mode status", commands.run_mode_status)
    for switch in ModeSwitch:
        switch_parser = add_command(mode_commands, switch.value, f"mode {switch.value}", commands.run_mode_set)
        switch_parser.set_defaults(switch=switch)
        switch_parser.add_argument(
            "--wait-seconds",
            type=non_negative_number,
            default=0.0,
            help="keep trying for this long while the coordinator answers producer_busy (default: do not retry)",
        )
        if switch is ModeSwitch.ON:
            _add_pair_arguments(switch_parser)


def _add_pair_arguments(switch_parser: argparse.ArgumentParser) -> None:
    switch_parser.add_argument(
        "--pair", type=_pair_name, help="the <profile>/<quant> pair to load (default: the backend's default pair)"
    )
    switch_parser.add_argument(
        "--allow-candidate",
        action="store_true",
        help="load a pair that has not passed qualification yet; for an owner or a qualification run",
    )


def _pair_name(text: str) -> str:
    profile, separator, quant = text.partition("/")
    if not (profile and separator and quant) or "/" in quant:
        raise argparse.ArgumentTypeError("must be <profile>/<quant>, for example flux3-klein/bf16")
    return text
