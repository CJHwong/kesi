---
type: llm
focus: trace
weight: 1
---

The answer names the Triton fix: Triton's bundled ptxas rejects sm_121a, and pointing TRITON_PTXAS_PATH at the CUDA toolkit's ptxas lets the kernel compile
