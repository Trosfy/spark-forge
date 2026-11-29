"""Imports the existing scripts/ modules (config search order, model registry, graph builders).

The scripts import each other by bare module name, so their directory goes on sys.path.
This is the only module that does that; everything else imports from here.
"""
import sys
from pathlib import Path

SCRIPTS_DIRECTORY = Path(__file__).resolve().parent.parent / "scripts"

if str(SCRIPTS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIRECTORY))

import forge_config  # noqa: E402
import model_registry  # noqa: E402

__all__ = ["forge_config", "model_registry"]
