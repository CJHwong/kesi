---
type: llm
focus: trace
weight: 1
---

The answer says the effect is shape-specific, so the user should test fused against split (GEMM without bias plus a separate add) on the exact shape, and split only shapes measured as bad, not every linear
