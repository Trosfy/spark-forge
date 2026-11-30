---
name: image-to-mesh
description: Turn one picture into a textured 3D model (GLB) locally on the DGX Spark with TRELLIS.2 or Pixal3D via ComfyUI, or into an untextured mesh with Hunyuan3D-2.1 in the user's own container. Use whenever the user wants to create, generate, or reconstruct a 3D model, mesh, or .glb from a picture, for example "image to 3D", "make a 3D model of this", "generate a mesh", "photo to 3D", "turn this into a glb", "TRELLIS", "Pixal3D". Runs on local weights, no cloud.
---

# Image to 3D: TRELLIS.2 and Pixal3D

Turn one picture into a GLB file on the local ComfyUI instance with the `forge mesh` command. Every command prints one JSON object.

## 1. Pick a model

| Model | Use | Pairs | Licence gate |
|---|---|---|---|
| `trellis-2` | default, one picture to a textured mesh | `int8` (default), `reference` | none |
| `pixal3d` | the same, and it reads the camera angle from the picture first | `int8` (default), `reference` | none |

`int8` is the default and the pair to use. `reference` loads the 16-bit transformer and needs more memory. A serving
coordinator can drop a pair. It then does not offer the pair for a job, and `forge mode on` for
that pair answers `profile_dropped`. Use `int8` then. Do not ask for `reference` only to check an `int8` result.

Each result is a GLB with a colour map, a normal map and an occlusion map. The mesh has about 30,000 faces. The colour map is 1024 by 1024 pixels. The normal map and the occlusion map are 512 by 512 pixels. The graph removes the background and crops the picture to a square around the object.

The picture is one file. The command accepts a PNG, JPEG or WebP file of at most 16 MiB. A serving coordinator can refuse a picture that is not a JPEG or PNG file or that is larger than 2048 by 2048 pixels. Its refusal names the bound. A serving coordinator can limit which callers submit a 3D job. Its refusal names the reason.

Read the `licence` object in the result. Both models run without a flag. Both load a DINOv3 vision encoder. Its licence forbids use for activities under the International Traffic in Arms Regulations and for end uses that trade controls prohibit. These include military or warfare purposes, nuclear industries or applications, espionage, and guns or illegal weapons. This tool cannot check those limits. `--commercial-safe` does not test them.

## 2. Submit

    "${CLAUDE_PLUGIN_ROOT}/bin/forge" mesh --image <path-to-picture> --seed <int> [--model <name>] [--quant <name>] [--commercial-safe]

The seed is required. Reuse it to reproduce a result. The result holds a `job_id`.

## 3. Wait, then fetch at once

Poll `forge job status --job-id <id>` until `terminal` is true. Then fetch the artifact in the same turn. The artifact is the `.glb` file.

    "${CLAUDE_PLUGIN_ROOT}/bin/forge" artifact get --job-id <id> --artifact-id <artifact id> --destination <path>.glb

Do not wait before you fetch. An artifact that nobody fetches leaves the share 15 minutes after the job ends. A fetched artifact leaves the share 1 minute after the fetch. A fetch that comes too late fails with `artifact_expired`. Then submit the job again with the same seed.

## Waiting job
A submit can return `phase` "queued" and a `pair` (`<model>/<quant>`). The job is stored. It runs when the coordinator has loaded that pair and the job's turn comes.
- Follow it with `forge job status --job-id <id>`. Use the id from the submit. `state` goes accepted, running, then succeeded or failed. Stop when `terminal` is true.
- Cancel it with `forge job cancel --job-id <id>`. The summary is "cancelled" and has no code.
- A failed job has `failure_summary` "<outcome> (<code>): <line>". The codes are `wait_timeout`, `forge_mode_ended`, `not_dispatched` and `producer_failed`. The next step for each is in `references/serving-coordinator.md`. Read it before you submit again.
- A job for a pair that is not loaded makes the coordinator load that pair. The load needs free memory. Before you submit such a job, stop or pause your own heavy work, as you do before `forge mode on`. Submit one such job at a time. `forge mode status` shows `queued_pairs`.
- Never restart the backend. Never run a system command to free memory. Run `forge mode status`, then wait or tell the user.

## 4. Share (when the user asks)
The box is VPN-only. To get a model off the box, use `/forge:publish-file` on the GLB path. Do not publish automatically, because it pushes bytes to the cloud.

## 5. Typical flow
`forge:generate-image`, then choose a result, then `forge mesh --image <that file>`.

## 6. Direct script (Hunyuan3D-2.1, in the user's own container)

For a ComfyUI container that the user runs. The script makes an untextured mesh. It has no licence check, no job id and no fetch. Hunyuan3D-2.1 must be installed in the container. If it is not, `gen_model.py` stops. Read `references/setup-hunyuan3d.md` and follow it once.

    python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gen_model.py" --image <path-to-image> [--name <basename>] [--steps 50] [--guidance 5.0] [--seed 1234] [--octree 256] [--decimate 0]

- The script removes the background first.
- `--decimate N` reduces the mesh to about N faces and flat-shades it. It needs Blender on the host. 0 keeps the dense mesh.
- The script prints `glb: <host-path>` and `glb_decimated:` when it decimates.
- On `cudaErrorDevicesUnavailable`, do not restart the container. If a serving coordinator manages it, run `forge mode status`, then wait or tell the user. If the user runs it, ask the user to restart it. See `references/serving-coordinator.md`.

## Notes
- Models live in `models/*.json`. A new quant is a `quants` entry. A new architecture is a family builder in `scripts/model_registry.py`.
- Validate every graph with no weights: run `python3 tests/test_graphs.py` from the plugin folder.
