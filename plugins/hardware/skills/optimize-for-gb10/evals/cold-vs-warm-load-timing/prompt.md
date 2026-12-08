---
tags: [skill-creator]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

I'm trying to speed up startup of our LLM serving process on a DGX Spark. First start after I edited the loader took 70 s, then I restarted it and it took 41 s, so I think my loader change saved 40%. Then after a reboot it went back to 70 s again. What's going on and how should I measure this?
