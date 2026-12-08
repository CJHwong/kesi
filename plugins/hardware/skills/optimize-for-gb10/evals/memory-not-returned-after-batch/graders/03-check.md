---
type: llm
focus: trace
weight: 1
---

The answer says to read free memory from MemAvailable in /proc/meminfo rather than mem_get_info alone, because CPU and GPU share one memory pool on GB10
