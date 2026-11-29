# Serving coordinator: waiting jobs, mode and memory

Read this file when a `forge` command talks to a managed backend. A managed backend runs behind a serving coordinator. The coordinator loads and unloads models. You do not.

## Never restart the backend, never free memory

Never restart a container, a service or a pod of a managed backend. Never run a system command to free memory. This includes dropping the page cache. The coordinator owns the models in memory. A restart or a cache drop by an agent can break a job that runs.

Do this instead:
1. Run `forge mode status`.
2. Wait and read it again, or tell the user what you see.

For a ComfyUI that the user runs himself, ask the user to restart it. Do not restart it yourself.

## Mode

- `forge mode status` shows the mode. The `view` object holds `queued_pairs`: the pairs that wait, at most 16. An older coordinator sends no such key.
- `forge mode off` ends the mode.
- `forge mode on [--pair <profile>/<quant>] [--wait-seconds <n>]` loads a pair. Without `--pair` it loads the default pair of the backend. `--allow-candidate` loads a pair that has not passed qualification. Use it only when the user asks.
- A backend without a mode makes these commands fail with `unsupported`.

`mode on` can fail with `producer_busy`. It means that a job runs or waits, and the coordinator refuses an `on` that names another pair until the jobs end. The error details can hold `retry_after_seconds`. With `--wait-seconds <n>`, forge sends the command again after that pause, until `n` seconds have passed. Without it, forge reports the refusal at once. Do not cancel the user's job to make a switch go through.

`mode on` can also fail with `start_memory_short`. It means that the machine has too little free memory to start the pair, or that the coordinator could not read the memory. forge reports this refusal at once, also with `--wait-seconds`. Stop or pause your own heavy work, and send the command again later. Do not stop a service that is not yours.

## Memory rule

A job for a pair that is not loaded makes the coordinator load that pair. The load needs free memory on the machine. Before you submit such a job:
1. Stop or pause your own heavy work, as you do before `forge mode on`.
2. Submit one such job at a time.

## End codes of a job

A job that ends with `state` "failed" has a `failure_summary` of the form "<outcome> (<code>): <line>". Read the line first. It says more than the code.

| Code | Meaning | Next step |
|---|---|---|
| `wait_timeout` | The job waited too long for its model or its turn. | Run `forge mode status`. Submit again later, when `queued_pairs` is short. |
| `forge_mode_ended` | The mode ended while the job waited. | Tell the user. Submit again after the mode is on. |
| `not_dispatched` | The coordinator did not start the job. | Run `forge mode status`. Submit again one time. Then tell the user. |
| `producer_failed` | The image producer failed on the job. | Tell the user the line. Do not submit again in a loop. |

A job that you cancel ends with the summary "cancelled" and has no code.
