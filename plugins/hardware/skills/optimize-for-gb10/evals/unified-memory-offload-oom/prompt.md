---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

Our video generation pipeline OOMs on the DGX Spark at 1280x704, so I turned on enable_model_cpu_offload() like I would on a 4090. Now it's much slower and still tight on memory. Loading the checkpoint also takes forever. nvidia-smi shows memory usage as N/A so I can't even tell what's using what. Help me figure out what to do.
