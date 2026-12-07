---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

My TTS model runs in its own venv with torch 2.7.1+cu128 on our DGX Spark (it pins torch<2.8 upstream). GPU utilization looks high but generation is way slower than I expected for a 2B model, and torch.profiler shows no CUDA kernels at all, just CPU ops. What is going on and how should I investigate and fix it?
