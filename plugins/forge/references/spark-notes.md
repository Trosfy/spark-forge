# DGX Spark runtime notes (unified memory + ComfyUI)

The Spark shares one ~119 GB pool across CPU, GPU, containers, and page cache.
Generation is reliable when there is real headroom; `env_check.sh` checks for it.

- **Free-memory headroom.** Below ~40 GB free, generation can partial-offload
  and slow down. Page cache masks true free memory. Do not run a system command to
  free it. Stop your own heavy work, and ask the user before you stop a service.
- **Stale CUDA context.** A long-lived ComfyUI container can wedge new GPU work
  (`cudaErrorDevicesUnavailable`, or it refuses small allocations with GBs free).
  Do not restart the backend. If a coordinator manages it, run `forge mode status`
  and wait or report (see `serving-coordinator.md`). If the user runs ComfyUI
  himself, ask the user to restart it.
- **Cold load.** The first image pays the weight load. Later images are faster
  while the weights stay resident.
