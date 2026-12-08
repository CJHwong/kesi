---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

I swapped our text embedding model on the DGX Spark to a pre-quantized NVFP4 checkpoint from the hub. The file is a quarter of the size, but throughput is the same as bf16 and the process uses about as much memory as before. Did NVFP4 even do anything?
