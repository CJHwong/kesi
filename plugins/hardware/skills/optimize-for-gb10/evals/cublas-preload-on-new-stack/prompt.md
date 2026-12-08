---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

We serve a Whisper-style ASR model on a DGX Spark with torch 2.15.0+cu132. I read that on GB10 you should load nvidia-cublas-cu12==12.9.1.4 before importing torch because the bundled cuBLAS runs bf16 GEMMs on a slow SIMT kernel. I want to add that preload to our server image. Anything I should know first?
