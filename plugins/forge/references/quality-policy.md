# Quality policy

Default to the higher-quality option when the only cost is wall-clock time:

- Prefer higher precision (fp16 over fp8 over fp4) where memory allows.
- Reuse an explicit seed to reproduce a result; vary it to explore.

Generation here is local: there is no per-image cost, only time.
