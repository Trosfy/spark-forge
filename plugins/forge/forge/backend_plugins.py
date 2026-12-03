"""Resolve an explicitly configured, trusted backend plugin factory."""
from __future__ import annotations

import os
import stat
import sys
from collections.abc import Callable, Mapping
from importlib import import_module
from pathlib import Path

from forge.backend import Backend
from forge.errors import ErrorCode, ForgeError

BackendFactory = Callable[[Mapping[str, str]], Backend]
PLUGIN_KEY = "FORGE_BACKEND_PLUGIN"
PATH_KEY = "FORGE_BACKEND_PLUGIN_PATH"


def load_factory(
    config: Mapping[str, str], backend_name: str, *, is_builtin: bool
) -> BackendFactory | None:
    reference = config.get(PLUGIN_KEY)
    if not reference:
        return None
    if is_builtin:
        raise ForgeError(ErrorCode.INVALID_CONFIGURATION, f"{PLUGIN_KEY} cannot replace a built-in backend")

    module_name, _, attribute = reference.partition(":")
    if not attribute.isidentifier() or not all(part.isidentifier() for part in module_name.split(".")):
        raise ForgeError(ErrorCode.INVALID_CONFIGURATION, f"{PLUGIN_KEY} must be module:attribute")

    path = config.get(PATH_KEY)
    original_path = sys.path
    if path:
        sys.path = [str(_checked_directory(path)), *original_path]
    try:
        module = import_module(module_name)
    except (Exception, SystemExit) as failure:
        raise ForgeError(
            ErrorCode.INVALID_CONFIGURATION,
            f"cannot import backend plugin module '{module_name}' ({type(failure).__name__})",
        ) from failure
    finally:
        if path:
            sys.path = original_path

    exports = vars(module)
    if exports.get("BACKEND_NAME", backend_name) != backend_name:
        raise ForgeError(ErrorCode.INVALID_CONFIGURATION, "plugin BACKEND_NAME must match FORGE_BACKEND")
    factory = exports.get(attribute)
    if not callable(factory):
        raise ForgeError(ErrorCode.INVALID_CONFIGURATION, f"{PLUGIN_KEY} must name a callable module attribute")
    return factory


def _checked_directory(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise ForgeError(ErrorCode.INVALID_CONFIGURATION, f"{PATH_KEY} must be absolute")
    try:
        path = path.resolve(strict=True)
        info = path.stat()
    except (OSError, RuntimeError, ValueError) as failure:
        raise ForgeError(ErrorCode.INVALID_CONFIGURATION, f"{PATH_KEY} must be an accessible directory") from failure
    if not stat.S_ISDIR(info.st_mode):
        raise ForgeError(ErrorCode.INVALID_CONFIGURATION, f"{PATH_KEY} must be a directory")
    if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise ForgeError(ErrorCode.INVALID_CONFIGURATION, f"{PATH_KEY} must not be group- or world-writable")
    if info.st_uid not in (0, os.geteuid()):
        raise ForgeError(ErrorCode.INVALID_CONFIGURATION, f"{PATH_KEY} must be owned by root or the current user")
    return path
