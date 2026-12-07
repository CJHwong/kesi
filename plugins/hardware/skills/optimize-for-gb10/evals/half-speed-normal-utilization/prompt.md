---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

Since last week every job on our DGX Spark takes about twice as long as before: image generation, video, even a plain matmul benchmark. Nothing changed in the code or the venvs. nvidia-smi shows the GPU at 98% utilization during a run, so it is clearly busy. I already rebooted it and it is still slow. What should I check?
