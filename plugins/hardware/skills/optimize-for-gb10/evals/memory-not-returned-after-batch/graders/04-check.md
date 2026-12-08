---
type: llm
focus: trace
weight: 1
---

The answer says a killed engine process keeps its memory for a short time while it unmaps (about 1.2 to 1.6 s measured), so the parent should wait for the whole process group to exit, with a bound, before admitting the next job
