---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

I'm tuning a custom FlashAttention forward kernel on our H100 cluster. The SM90 wgmma path underperforms at head dim 128 and seq 8k. How should I profile it with Nsight Compute and what should I look at?
