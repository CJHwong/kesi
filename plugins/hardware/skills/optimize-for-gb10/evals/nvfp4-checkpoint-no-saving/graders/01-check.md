---
type: llm
focus: trace
weight: 1
---

The answer says the storage format is not the compute format: a loader can decode an NVFP4 checkpoint to bf16 at load, or widen it to bf16 on every call
