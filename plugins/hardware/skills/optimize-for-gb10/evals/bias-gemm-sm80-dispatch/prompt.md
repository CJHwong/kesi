---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

In our audio codec decoder on a DGX Spark, nsys shows one projection, an nn.Linear with bias at about 1800 x 2048 x 8192, running a kernel with wmma and sm80 in its name and taking around 4 ms. The other linears are nvjet and fast. torch 2.15. I was going to just drop bias=True from all the linears in the model. Good idea?
