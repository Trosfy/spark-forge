"""Configuration loading and backend selection.

The backend is chosen by configuration alone: the FORGE_BACKEND key, read through the
existing search order in scripts/forge_config.py. No command-line argument reaches this
module, and there is no probing or fallback from one backend to another.
"""
from __future__ import annotations

import os
from collections.abc import Mapping

from forge.backend import Backend
from forge.backend_plugins import BackendFactory, load_factory
from forge.comfyui_backend import ComfyUiBackend
from forge.errors import ErrorCode, ForgeError
from forge.script_modules import forge_config

BACKEND_CONFIG_KEY = "FORGE_BACKEND"
DEFAULT_BACKEND_NAME = ComfyUiBackend.name

BACKEND_FACTORIES: dict[str, BackendFactory] = {
    ComfyUiBackend.name: ComfyUiBackend.from_config,
}


BACKEND_KEYS = (BACKEND_CONFIG_KEY, "FORGE_BACKEND_PLUGIN", "FORGE_BACKEND_PLUGIN_PATH")


def load_configuration() -> Mapping[str, str]:
    """The script configuration, with the environment overriding the backend keys as it does every other key."""
    try:
        config = dict(forge_config.load())
    except (OSError, UnicodeDecodeError) as failure:
        raise ForgeError(
            ErrorCode.INVALID_CONFIGURATION, f"cannot read the forge configuration: {failure}"
        ) from failure
    config.update((key, os.environ[key]) for key in BACKEND_KEYS if key in os.environ)
    return config


def select_backend(config: Mapping[str, str]) -> Backend:
    backend_name = config.get(BACKEND_CONFIG_KEY) or DEFAULT_BACKEND_NAME
    factory = BACKEND_FACTORIES.get(backend_name)
    plugin_factory = load_factory(config, backend_name, is_builtin=factory is not None)
    if plugin_factory is not None:
        return plugin_factory(config)
    if factory is None:
        raise ForgeError(
            ErrorCode.UNKNOWN_BACKEND,
            f"{BACKEND_CONFIG_KEY} names an unknown backend '{backend_name}'",
            {"available": sorted(BACKEND_FACTORIES)},
        )
    return factory(config)
