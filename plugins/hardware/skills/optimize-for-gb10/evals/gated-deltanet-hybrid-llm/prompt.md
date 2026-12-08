---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

We serve a hybrid-attention LLM on a DGX Spark: most of its layers are Gated DeltaNet linear attention, the rest full attention. Prefill on a 32k prompt is several times slower than a plain transformer of the same size on the same box, and decode is slow too. The full-attention layers look fine in a quick profile. What is going on and how do I find out?
