"""Argument types and the command registration helper that every command module shares."""
from __future__ import annotations

import argparse
import math
import re
from typing import Any

MAX_SEED = 2**64 - 1
SHA256_HEX_PATTERN = re.compile(r"[0-9a-fA-F]{64}")


def add_command(command_parsers: Any, name: str, command_name: str, handler: Any) -> argparse.ArgumentParser:
    command_parser = command_parsers.add_parser(name, add_help=False, allow_abbrev=False)
    command_parser.set_defaults(handler=handler, command_name=command_name)
    return command_parser


def non_empty_text(text: str) -> str:
    if not text.strip():
        raise argparse.ArgumentTypeError("must not be empty")
    return text


def integer(text: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from None


def positive_integer(text: str) -> int:
    number = integer(text)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def positive_number(text: str) -> float:
    number = _finite_number(text)
    if not number > 0:
        raise argparse.ArgumentTypeError("must be a finite number greater than zero")
    return number


def non_negative_number(text: str) -> float:
    number = _finite_number(text)
    if number < 0:
        raise argparse.ArgumentTypeError("must be a finite number, zero or more")
    return number


def seed(text: str) -> int:
    value = integer(text)
    if not 0 <= value <= MAX_SEED:
        raise argparse.ArgumentTypeError(f"must be between 0 and {MAX_SEED}")
    return value


def sha256_hex(text: str) -> str:
    if not SHA256_HEX_PATTERN.fullmatch(text):
        raise argparse.ArgumentTypeError("must be 64 hexadecimal characters")
    return text.lower()


def _finite_number(text: str) -> float:
    try:
        number = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None
    if not math.isfinite(number):
        raise argparse.ArgumentTypeError("must be a finite number")
    return number
