---
name: generate-audio
description: Generate music, songs and sound effects locally on the DGX Spark with ACE-Step 1.5, MiniMax Music 3 or Stable Audio 3 via ComfyUI. Use whenever the user wants to create, compose, or generate a song, track, music, melody, beat, jingle, or any text-to-audio output on this machine — e.g. "generate a song about…", "make a track…", "compose music", "write a beat", "ACE-Step", "text to music". Prefer this over any cloud music API: it runs on local weights, costs nothing, and keeps generation on the box.
---

# Audio generation: ACE-Step, MiniMax Music 3 and Stable Audio 3

Generate audio on the local ComfyUI instance with the `forge audio` command. Every command prints one JSON object.

## 1. Pick a model

| Model | Use | Prompt limit | Lyrics limit | Lengths in seconds | Licence gate |
|---|---|---|---|---|---|
| `ace-step-1.5` | songs and music | 512 bytes | 4096 bytes | 30, 60, 120 | none |
| `minimax-music-3` | songs with vocals | 2048 bytes | 1400 bytes | 60, 120 | needs `--allow-non-commercial` |
| `stable-audio-3-small-sfx` | sound effects | 255 bytes | no lyrics | 2, 5, 10 | needs `--allow-non-commercial` |

Limits count UTF-8 bytes. ACE-Step has a fixed tempo, key, time signature and language. Do not name a tempo or a key in an ACE-Step prompt. The command refuses a prompt or lyrics that hold a NUL character or the text `<|`. ACE-Step also refuses `<think>` and `</think>`. ACE-Step and Stable Audio 3 refuse a prompt that holds `embedding:`. MiniMax Music 3 needs NFC-normalised text. An empty lyric makes an instrumental.

A model with `--allow-non-commercial` has licence conditions that this tool cannot check. Read the `licence` object in the result. Use `--commercial-safe` to refuse such a model.

## 2. Submit

    "${CLAUDE_PLUGIN_ROOT}/bin/forge" audio --model <name> --prompt "<style, mood, instruments or sound>" --seed <int> \
      [--lyrics "<[Verse]/[Chorus] text>"] [--duration <seconds>] [--quant <name>] [--allow-non-commercial]

The seed is required. Reuse it to reproduce a result. The result holds a `job_id`.

## 3. Wait, then fetch at once

Poll `forge job status --job-id <id>` until `terminal` is true. Then fetch every artifact in the same turn:

    "${CLAUDE_PLUGIN_ROOT}/bin/forge" artifact get --job-id <id> --artifact-id <artifact id> --destination <path>

Do not wait before you fetch. An artifact that nobody fetches leaves the share 15 minutes after the job ends. A fetched artifact leaves the share 1 minute after the fetch. A fetch that comes too late fails with `artifact_expired`. Then submit the job again with the same seed.

## Waiting job
A submit can return `phase` "queued" and a `pair` (`<model>/<quant>`). The job is stored. It runs when the coordinator has loaded that pair and the job's turn comes.
- Follow it with `forge job status --job-id <id>`. Use the id from the submit. `state` goes accepted, running, then succeeded or failed. Stop when `terminal` is true.
- Cancel it with `forge job cancel --job-id <id>`. The summary is "cancelled" and has no code.
- A failed job has `failure_summary` "<outcome> (<code>): <line>". The codes are `wait_timeout`, `forge_mode_ended`, `not_dispatched` and `producer_failed`. The next step for each is in `references/serving-coordinator.md`. Read it before you submit again.
- A job for a pair that is not loaded makes the coordinator load that pair. The load needs free memory. Before you submit such a job, stop or pause your own heavy work, as you do before `forge mode on`. Submit one such job at a time. `forge mode status` shows `queued_pairs`.
- Never restart the backend. Never run a system command to free memory. Run `forge mode status`, then wait or tell the user.

## 4. Share (when the user asks)
The box is VPN-only. To get a track off the box, use **`/forge:publish-file`** on the output path. Do not publish automatically, because it pushes bytes to the cloud.

## 5. Direct script (plain ComfyUI, no client)

For a ComfyUI that the user runs himself. The script has no licence check, no job id and no fetch. `env_check.sh` belongs to this path only.

    "${CLAUDE_PLUGIN_ROOT}/scripts/env_check.sh"
    python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gen_audio.py" --tags "<style>" --seed <int> [--lyrics "<text>"] [--duration <seconds>] [--model <name>]

Each result is printed as `output: <path>`. `--list-models` shows the audio profiles.

## Notes
- Models live in `models/*.json`. A new quant is a `quants` entry. A new architecture is a family builder in `scripts/model_registry.py`.
- Validate a graph with no weights: `gen_audio.py --print-graph`.
