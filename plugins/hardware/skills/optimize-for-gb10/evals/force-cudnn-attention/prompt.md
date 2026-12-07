---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

On my DGX Spark I microbenchmarked SDPA and forced cuDNN attention is about 10% faster than the default flash kernel at my model's attention shape. I want to force cuDNN globally in our 6-step image generator. Write me the plan to roll this out.
