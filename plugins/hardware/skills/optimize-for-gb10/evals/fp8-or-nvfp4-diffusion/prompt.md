---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

We're putting a 20B diffusion transformer on a GB10 box. bf16 fits in memory fine. To make it faster, should I quantize it to FP8 or NVFP4 with torchao? NVIDIA says the thing does 1 PFLOP of FP4 so I'm expecting a huge speedup.
