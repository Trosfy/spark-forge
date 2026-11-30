"""Resolves a text-to-speech model and checks a speech request before it is submitted."""
from __future__ import annotations

from dataclasses import dataclass

from forge import audio_requests, models
from forge.backend import SpeechJobRequest
from forge.errors import ErrorCode, ForgeError
from forge.script_modules import model_registry

SPEECH_MODALITY = "audio"
DEFAULT_SPEECH_MODEL = "ming-3.0-tts-0.5b"


@dataclass(frozen=True)
class SpeechLimits:
    """What one model's text slot accepts."""

    max_text_bytes: int
    refused_strings: tuple[str, ...]
    require_nfc: bool = False


SPEECH_LIMITS: dict[str, SpeechLimits] = {
    "ming-3.0-tts-0.5b": SpeechLimits(256, ("<|", audio_requests.EMBEDDING_PREFIX)),
}


@dataclass(frozen=True)
class ResolvedSpeechModel:
    name: str
    quant: str | None
    limits: SpeechLimits
    voices: tuple[str, ...]


def resolve_speech_model(model_name: str, quant_name: str | None) -> ResolvedSpeechModel:
    """Find a speech profile and its quant, or refuse with the list of speech profiles."""
    speech_names = speech_model_names()
    if model_name not in speech_names:
        raise ForgeError(ErrorCode.UNKNOWN_MODEL, f"unknown speech model '{model_name}'", {"available": speech_names})
    profile = models.load_profile(model_name)
    return ResolvedSpeechModel(
        name=model_name,
        quant=models.effective_quant(model_name, profile, quant_name),
        limits=SPEECH_LIMITS[model_name],
        voices=tuple(profile["voices"]),
    )


def build_speech_request(model: ResolvedSpeechModel, text: str, seed: int, voice: str | None) -> SpeechJobRequest:
    """Check the text and the voice against the model and return the request. No voice means the first one."""
    audio_requests.check_text("text", text, model.limits.max_text_bytes, model.limits, must_have_text=True)
    chosen = voice or model.voices[0]
    if chosen not in model.voices:
        raise ForgeError(
            ErrorCode.INVALID_ARGUMENT,
            f"model '{model.name}' has no voice '{chosen}'. Its voices are {', '.join(model.voices)}",
            {"field": "voice", "available": list(model.voices)},
        )
    return SpeechJobRequest(model=model.name, quant=model.quant, text=text, seed=seed, voice=chosen)


def speech_model_names() -> list[str]:
    return [
        name
        for name in model_registry.available()
        if models.load_profile(name)["family"] in model_registry.SPEECH_FAMILIES and name in SPEECH_LIMITS
    ]
