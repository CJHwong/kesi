---
type: llm
focus: trace
weight: 1
---

The answer says glibc can keep freed host pages in its arena after a large host-side transient, and suggests malloc_trim(0), which returned about 2.7 to 3.2 GiB in one measured child
