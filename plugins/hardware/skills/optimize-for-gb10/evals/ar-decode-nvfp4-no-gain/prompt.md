---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

I have an autoregressive music generation model on a GB10. Decode is about 40 tok/s in bf16. I quantized the LM to NVFP4 with torchao expecting 3-4x, and it's barely faster. Why, and what should I try next?
