# spark-forge

Local generative-AI skills for the **NVIDIA DGX Spark** (GB10 / Blackwell), packaged
as a Claude Code plugin. Generate **images** with FLUX.2 and **3D models** with
Hunyuan3D — on local weights, through a local ComfyUI — and publish results to S3.

[![ci](https://github.com/Trosfy/spark-forge/actions/workflows/ci.yml/badge.svg)](https://github.com/Trosfy/spark-forge/actions/workflows/ci.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

This repo is both a **Claude Code plugin marketplace** (the `forge` plugin) and the
**Spark setup** to stand the stack up. The code is MIT; the models are not — see
[THIRD_PARTY.md](THIRD_PARTY.md) (several are non-commercial).

## What's inside

| Path | What |
|---|---|
| `plugins/forge/` | The `forge` plugin: skills `forge:generate-image` and `forge:image-to-mesh`, plus the scripts they run |
| `plugins/game-assets/` | The `game-assets` plugin: techniques that turn generated pictures into game assets |
| `infra/` | Terraform (and a no-Terraform fallback) for a private S3 artifact bucket |
| `setup/` | Spark provisioning — model manifest + Hunyuan3D setup (the delta on top of NVIDIA's base) |
| `config.example` | Copy to `~/.config/forge/config` |

## Skills

**`forge`** — use the stack:
- **`/forge:generate-image`** — text-to-image with FLUX 3 Image Klein (the default), FLUX.2 dev or Klein, Z-Image Turbo, Qwen-Image or Krea 2, through the `forge image` command or ComfyUI.
- **`/forge:image-to-mesh`** — image-to-3D (GLB) through the `forge mesh` command with TRELLIS.2 or Pixal3D, or with Hunyuan3D-2.1 through the direct script (optional decimation to low-poly).
- **`/forge:generate-audio`** — music and sound effects with ACE-Step 1.5, MiniMax Music 3 or Stable Audio 3 (prompt + lyrics → an audio file).
- **`/forge:generate-speech`** — one spoken line in a built-in voice with Ming 3.0 TTS (text + seed → a FLAC file), through the `forge speech` command.
- **`/forge:generate-video`** — image-to-video / first-last-frame with WAN 2.2 (14B + 5B) or HunyuanVideo 1.5 (start [+ end] image → MP4).
- **`/forge:publish-file`** — push a local file/result off the headless box to S3+CloudFront and return a shareable (signed) download URL.

**`game-assets`**: techniques for game art. Generation goes through the `forge:generate-image` skill.
- `/game-assets:layered-background`: one generated picture becomes parallax layers for a 2D scene (depth cut on the CPU, graded layers, foreground silhouettes, measured checks).

**`forge-setup`** — provision the stack:
- **`/forge-setup:provision-cdn`** — provision the S3 + CloudFront download infra (Terraform) and wire the config; plans first, applies on confirmation.

## Models & quantizations

`forge:generate-image`, `forge:generate-audio`, `forge:generate-speech`, and `forge:generate-video` run off one small registry: a **family** is a ComfyUI graph (code), a **model**
is a profile (`plugins/forge/models/*.json`) of shared params, and each model carries a
**`quants`** map — one entry per quantization (NVFP4 / BF16 / FP8 / GGUF) that overrides only
the weights that change. Select one with `--quant` (or `FORGE_QUANT`):

```
python3 plugins/forge/scripts/gen_image.py --list-models
python3 plugins/forge/scripts/gen_image.py --model z-image-turbo --quant fp8 --prompt "..." --seed 7
python3 plugins/forge/scripts/gen_image.py --model flux2-dev --print-graph --prompt x --seed 1   # dry-run, no weights
python3 plugins/forge/scripts/gen_audio.py --model ace-step-1.5 --tags "lofi hip hop, mellow keys" --seed 7
```

Adding a model is a profile JSON; a new architecture is one graph builder in `scripts/`
registered in `model_registry.FAMILIES`. `--print-graph` builds the graph with no ComfyUI or
weights — the same check CI runs across every model × quant.

## Prerequisites

- A DGX Spark (or any box) running **ComfyUI with the FLUX.2 nodes** in a container,
  with `input/` and `output/` bind-mounted to the host.
- **Docker**, **Claude Code**, and the **AWS CLI** (for publishing). Optional:
  **Terraform** (bucket IaC) and **Blender** (mesh decimation).
- Models downloaded per [`setup/models.manifest`](setup/models.manifest).

Base OS/driver/container provisioning builds on NVIDIA's official
[DGX Spark Playbooks](https://github.com/NVIDIA/dgx-spark-playbooks); this repo
documents only the generation-stack delta in [`setup/`](setup/README.md).

## Install (Claude Code plugins)

```
/plugin marketplace add Trosfy/spark-forge
/plugin install forge@spark-forge    # use:       generate-image / image-to-mesh / publish-file
/plugin install forge-setup@spark-forge    # provision: provision-cdn (optional)
```

Add via Git (as above), not a raw file URL — the marketplace serves the plugin by
relative path, which only resolves over Git.

## Configure (optional)

With ComfyUI in a container, the host input/output dirs are auto-detected from its
mounts and the defaults cover the rest — you can start with **no config**. Add config
only to override a default or to set S3:

```
sudo install -d /etc/forge && sudo cp config.example /etc/forge/config        # system-wide
# or: mkdir -p ~/.config/forge && cp config.example ~/.config/forge/config    # per-user
```

Search order: `$FORGE_CONFIG` > `~/.config/forge/config` > `/etc/forge/config`;
per key, environment > file > built-in default. See `config.example` for all keys.

### Backend plugins (forge CLI)

`FORGE_BACKEND` defaults to `comfyui`. To use an installed plugin, choose a name
that is not built in and set `FORGE_BACKEND_PLUGIN` to `module:attribute`. The
attribute can be dotted, for example `ExampleBackend.from_config`. Each part must
be a Python identifier and cannot start and end with double underscores. The
final attribute must be a callable that takes the resolved configuration mapping
and returns a `Backend`. If the module exports `BACKEND_NAME`, it must match
`FORGE_BACKEND` exactly.

```sh
FORGE_BACKEND=example
FORGE_BACKEND_PLUGIN=example_backend:ExampleBackend.from_config
FORGE_BACKEND_PLUGIN_PATH=/path/to/backend-plugins
```

`FORGE_BACKEND_PLUGIN_PATH` is optional when the module is already importable.
If set, it must be an absolute path to an installed plugin directory that exists
before you run Forge. The configured and resolved directories, and each of their
ancestors up to `/`, must be owned by root or the user running Forge. None may be
group- or world-writable, even with the sticky bit set (as on `/tmp`). Forge adds
the resolved directory to the front of the Python search path only for the import.
Only configure plugins you trust: Python runs module-level code at import time,
before Forge can check the exports.
Leave `FORGE_BACKEND_PLUGIN` unset or empty to use built-in backend selection.

## Use

In Claude Code:

```
/forge:generate-image      # "generate an image of a brass astrolabe on dark velvet, seed 1234"
/forge:image-to-mesh      # "turn that image into a 3D model"
```

Or call the commands directly:

```
python3 plugins/forge/scripts/gen_image.py --prompt "a brass astrolabe on dark velvet" --seed 7
plugins/forge/bin/forge mesh --image <path>.png --seed 7
plugins/forge/bin/forge speech --text "Hold the line." --seed 7 --voice US_James
# the direct Hunyuan3D script, for a ComfyUI container that you run yourself
python3 plugins/forge/scripts/gen_model.py --image <path>.png --decimate 1500
```

## Outputs → S3 ("acting as cloud")

The Spark is VPN-only, so results are pushed to S3.

```
# one-time: create the bucket (Terraform)
cd infra && cp terraform.tfvars.example terraform.tfvars && $EDITOR terraform.tfvars
terraform init && terraform apply
# ...or without Terraform:
./infra/bootstrap_s3.sh my-bucket us-east-1

# publish a result
plugins/forge/scripts/publish_s3.sh <file> --url
```

Set `FORGE_S3_BUCKET` / `FORGE_S3_REGION` in your config. Credentials come from the
standard AWS credential chain (environment, a named profile, SSO, or an instance role)
— provide them however you normally do.

**Optional CloudFront (stable, headless download URLs).** Presigned URLs expire (≤12h
with temporary/STS credentials). For durable links, enable the optional CDN — the bucket
stays **private** and CloudFront serves it via Origin Access Control:

```
cd infra && terraform apply -var enable_cloudfront=true
# set FORGE_CDN_DOMAIN to the `cloudfront_domain` output; then `publish_s3.sh <file> --url`
# prints https://<domain>/<key> with no expiry. Anyone can run this in their own AWS account.
```

For **gated** downloads, enable signed URLs — bucket and CDN stay private and the
script mints short-lived signed URLs (signed with a CloudFront key, so unlike the S3
presign they aren't tied to your STS session):

```
openssl genrsa -out /etc/forge/cloudfront_private_key.pem 2048
openssl rsa -pubout -in /etc/forge/cloudfront_private_key.pem -out /etc/forge/cloudfront_public_key.pem
cd infra && terraform apply -var enable_cloudfront=true -var cloudfront_signed=true \
  -var cloudfront_public_key_path=/etc/forge/cloudfront_public_key.pem
# then set FORGE_CDN_KEY_PAIR_ID (cloudfront_key_pair_id output) + FORGE_CDN_PRIVATE_KEY in /etc/forge/config
```

**Terraform options.** State is **local** by default; for shared/remote state copy
`infra/backend.tf.example` → `infra/backend.tf` (S3 backend with native lockfile, no
DynamoDB; Terraform ≥ 1.10). Lifecycle is configurable — `expire_days`,
`noncurrent_expire_days`, `abort_multipart_days`. Custom domain: set `domain_name` +
`route53_zone_name` and the ACM cert (us-east-1) + DNS records are created and validated
automatically; or pass `acm_certificate_arn` to reuse an existing cert (e.g. a wildcard).
`public_read` / `--public` stays a simpler alternative for direct S3 URLs.

## Roadmap

Direction, not commitments — `spark-forge` ships FLUX.2 + Hunyuan3D today, and the model
registry and two-plugin layout are built to grow. Targets track current, ComfyUI-supported
models — the ones modern accelerators are being optimized for:

- **More image models** — Stable Diffusion XL, Qwen-Image, Z-Image Turbo, and FLUX.2 Klein,
  each a registry *family* (a ComfyUI graph + profiles), added as it's installed and tested.
- **Image editing** — Qwen-Image-Edit, as a `forge:edit` skill.
- **Audio** — music generation via ACE-Step 1.5 / 1.5-XL (`forge:generate-audio`).
- **`forge-setup:models`** — scripted model-weight provisioning, once there's a clean per-platform source.
- **Multi-platform** — profiles for non-DGX-Spark accelerators (Apple Silicon, AMD Ryzen AI Max+ /
  Strix Halo); the ComfyUI engine is already platform-agnostic, so it's mostly profiles + setup docs.
- **Hunyuan3D durability** — bind-mount the repo + weights out of the container's writable layer.

## Licenses

Code: [MIT](LICENSE). Models: see [THIRD_PARTY.md](THIRD_PARTY.md) — FLUX.2-dev and
Hunyuan3D-2.1 carry their own terms, **some non-commercial**. Provided **as-is** as a
personal project: no warranty, no support.
