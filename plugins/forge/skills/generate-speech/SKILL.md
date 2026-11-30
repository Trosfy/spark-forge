---
name: generate-speech
description: Speak one line of text in a built-in voice locally on the DGX Spark with Ming 3.0 TTS via ComfyUI. Use whenever the user wants spoken audio from text, for example "say this line", "text to speech", "voice line", "narration", "dialogue for a game character", "make this character speak". Runs on local weights, costs nothing, and keeps generation on the box. For music or sound effects use generate-audio.
---

# Speech generation: Ming 3.0 TTS

Generate one spoken line on the local ComfyUI instance with the `forge speech` command. Every command prints one JSON object.

## 1. Pick a voice

| Model | Use | Text limit | Voices | Licence gate |
|---|---|---|---|---|
| `ming-3.0-tts-0.5b` | one spoken line | 256 bytes | `US_James` (default), `UK_Charlotte` | none |

The limit counts UTF-8 bytes. The command refuses a text that is longer, that holds `<|` or `embedding:`, or that holds a NUL character. The refusal names the rule. Square brackets are text. Ming reads tags such as `[Laughter]` and `[Sigh]`.

A voice is a name from the list. The command refuses any other name before it submits. With no `--voice`, the command takes the first voice. The model has no free voice text and no reference recording.

The result is a FLAC file. Read the `licence` object in the result. The model and its node pack are MIT. The model card says that the built-in voices are for research and legitimate creative use. Do not use a voice to impersonate a real person without consent, to deceive, or for any illegal purpose.

## 2. Submit

    "${CLAUDE_PLUGIN_ROOT}/bin/forge" speech --text "<one or two sentences>" --seed <int> [--voice <name>] [--model <name>] [--quant <name>] [--commercial-safe]

The seed is required. Reuse it with the same text and voice to reproduce a result. The result holds a `job_id` and the `voice` that the job uses.

## 3. Wait, then fetch at once

Poll `forge job status --job-id <id>` until `terminal` is true. Then fetch the artifact in the same turn. The artifact is the `.flac` file.

    "${CLAUDE_PLUGIN_ROOT}/bin/forge" artifact get --job-id <id> --artifact-id <artifact id> --destination <path>.flac

Do not wait before you fetch. An artifact that nobody fetches leaves the share 15 minutes after the job ends. A fetched artifact leaves the share 1 minute after the fetch. A fetch that comes too late fails with `artifact_expired`. Then submit the job again with the same seed, text and voice.

## Waiting job
A submit can return `phase` "queued" and a `pair` (`<model>/<quant>`). The job is stored. It runs when the coordinator has loaded that pair and the job's turn comes.
- Follow it with `forge job status --job-id <id>`. Use the id from the submit. `state` goes accepted, running, then succeeded or failed. Stop when `terminal` is true.
- Cancel it with `forge job cancel --job-id <id>`. The summary is "cancelled" and has no code.
- A failed job has `failure_summary` "<outcome> (<code>): <line>". The codes are `wait_timeout`, `forge_mode_ended`, `not_dispatched` and `producer_failed`. The next step for each is in `references/serving-coordinator.md`. Read it before you submit again.
- A job for a pair that is not loaded makes the coordinator load that pair. The load needs free memory. Before you submit such a job, stop or pause your own heavy work, as you do before `forge mode on`. Submit one such job at a time. `forge mode status` shows `queued_pairs`.
- Never restart the backend. Never run a system command to free memory. Run `forge mode status`, then wait or tell the user.

## 4. Share (when the user asks)
The box is VPN-only. To get a line off the box, use `/forge:publish-file` on the output path. Do not publish automatically, because it pushes bytes to the cloud.

## 5. A ComfyUI that the user runs

`forge speech` also runs against a plain ComfyUI. That ComfyUI needs three things before the first job:
- The node pack `Saganaki22/ComfyUI-Ming-3-tts` at commit `1b154ead25d22bea6457f79cee26ed80afb45052`, in `custom_nodes`. A node pack runs code inside ComfyUI, so read it before you install it.
- The packages that the pack lists in its `requirements.txt`, which include `onnxruntime` and a `torchaudio` that fits the ComfyUI's torch.
- The file `model.safetensors` of `inclusionAI/Ming-3.0-tts-0.5B` in the folder `models/ming3_tts/Ming-3.0-tts-0.5b/`. The folder name ends in a lower-case `b`.

The graph never downloads a model. A missing file makes the job fail.

## Notes
- Models live in `models/*.json`. The voices of a model are its `voices` entry. A new voice is a name in that list that the model file holds.
- Validate the graph with no weights: run `python3 tests/test_graphs_speech.py` from the plugin folder.
