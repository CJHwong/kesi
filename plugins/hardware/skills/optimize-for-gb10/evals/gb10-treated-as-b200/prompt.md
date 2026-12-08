---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

We moved our 8B LLM chat server (bf16 weights, about 16 GB, batch 1) from a B200 to a DGX Spark. On the B200 it decoded about 180 tok/s. On the Spark we get about 13 tok/s. GB10 is the same Blackwell generation as B200 and has more memory than a 5090, so I expect at least 5090 speed. Something must be misconfigured. What is it?
