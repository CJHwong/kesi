---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

I'm porting a 3D Gaussian splatting renderer to our DGX Spark. It has a custom Triton rasterization kernel and a small CUDA extension. The Triton compile dies with a ptxas error about sm_121a. Since GB10 is Blackwell I was going to build everything for sm_100a and turn on the tcgen05 path the upstream repo has for B200. Is that the right plan?
