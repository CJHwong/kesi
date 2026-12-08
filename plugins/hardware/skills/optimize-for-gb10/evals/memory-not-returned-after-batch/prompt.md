---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

We run a batch job on a DGX Spark that embeds a few million images with a VLM encoder in a long-lived worker. After the batch finishes, the worker sits idle but MemAvailable stays about 30 GiB lower than before the job, and our other model service gets refused for memory. If I kill the worker, the next job sometimes still gets refused right after. Where is the memory going?
