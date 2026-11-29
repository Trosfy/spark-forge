"""Checks a text-to-audio request before it is submitted.

The limits come from the contract of each model. The backend would refuse the same
requests later. Checking them here gives the caller a clear error without a round trip.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from forge import models
from forge.backend import AudioJobRequest
from forge.errors import ErrorCode, ForgeError
from forge.script_modules import model_registry

AUDIO_MODALITY = "audio"
SPECIAL_TOKEN_STRINGS = ("<|", "<think>", "</think>")
EMBEDDING_PREFIX = "embedding:"


@dataclass(frozen=True)
class AudioLimits:
    """What one model's text slots and lengths accept. max_lyrics_bytes 0 means no lyrics slot."""

    max_prompt_bytes: int
    max_lyrics_bytes: int
    refused_strings: tuple[str, ...]
    require_nfc: bool
    duration_seconds: tuple[float, ...]


AUDIO_LIMITS: dict[str, AudioLimits] = {
    "ace-step-1.5": AudioLimits(512, 4096, (EMBEDDING_PREFIX, *SPECIAL_TOKEN_STRINGS), False, (30.0, 60.0, 120.0)),
    "stable-audio-3-small-sfx": AudioLimits(255, 0, (EMBEDDING_PREFIX,), False, (2.0, 5.0, 10.0)),
    "minimax-music-3": AudioLimits(2048, 1400, ("<|",), True, (60.0, 120.0)),
}


@dataclass(frozen=True)
class ResolvedAudioModel:
    name: str
    quant: str | None
    limits: AudioLimits


def resolve_audio_model(model_name: str, quant_name: str | None) -> ResolvedAudioModel:
    """Find an audio profile and its quant, or refuse with the list of audio profiles."""
    audio_names = _audio_model_names()
    if model_name not in audio_names:
        raise ForgeError(ErrorCode.UNKNOWN_MODEL, f"unknown audio model '{model_name}'", {"available": audio_names})
    profile = models.load_profile(model_name)
    quants = model_registry.quants_of(profile)
    quant = quant_name or profile.get("default_quant")
    if quant is not None and quant not in quants:
        raise ForgeError(
            ErrorCode.UNKNOWN_QUANT, f"unknown quant '{quant}' for model '{model_name}'", {"available": quants}
        )
    return ResolvedAudioModel(name=model_name, quant=quant, limits=AUDIO_LIMITS[model_name])


def build_audio_request(
    model: ResolvedAudioModel, prompt: str, seed: int, lyrics: str | None, duration_seconds: float | None
) -> AudioJobRequest:
    """Check every field against the model's limits and return the request."""
    limits = model.limits
    _check_text("prompt", prompt, limits.max_prompt_bytes, limits, must_have_text=True)
    if lyrics is not None:
        if limits.max_lyrics_bytes == 0:
            raise _invalid(f"model '{model.name}' takes no lyrics", {"field": "lyrics"})
        _check_text("lyrics", lyrics, limits.max_lyrics_bytes, limits, must_have_text=False)
    if duration_seconds is not None and duration_seconds not in limits.duration_seconds:
        allowed = [_plain_number(value) for value in limits.duration_seconds]
        raise _invalid(
            f"model '{model.name}' takes a duration of {', '.join(map(str, allowed))} seconds",
            {"field": "duration", "allowed_seconds": allowed},
        )
    return AudioJobRequest(
        model=model.name,
        quant=model.quant,
        prompt=prompt,
        seed=seed,
        lyrics=lyrics,
        duration_seconds=duration_seconds,
    )


def _check_text(field: str, text: str, max_bytes: int, limits: AudioLimits, *, must_have_text: bool) -> None:
    if must_have_text and not text.strip():
        raise _invalid(f"{field} must not be empty", {"field": field})
    if "\x00" in text:
        raise _invalid(f"{field} must not hold a NUL character", {"field": field})
    if limits.require_nfc and not unicodedata.is_normalized("NFC", text):
        raise _invalid(f"{field} must be NFC-normalised Unicode text", {"field": field})
    size = len(text.encode("utf-8"))
    if size > max_bytes:
        raise _invalid(
            f"{field} is {size} bytes; the model takes at most {max_bytes}",
            {"field": field, "bytes": size, "max_bytes": max_bytes},
        )
    for refused in limits.refused_strings:
        if refused in text.lower():
            raise _invalid(f"{field} must not hold '{refused}'", {"field": field, "refused": refused})


def _audio_model_names() -> list[str]:
    names = []
    for name in model_registry.available():
        if model_registry.modality_of(models.load_profile(name)) == AUDIO_MODALITY and name in AUDIO_LIMITS:
            names.append(name)
    return names


def _plain_number(value: float) -> int | float:
    return int(value) if value == int(value) else value


def _invalid(message: str, details: dict) -> ForgeError:
    return ForgeError(ErrorCode.INVALID_ARGUMENT, message, details)
