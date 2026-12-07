---
type: llm
focus: trace
weight: 1
---

The answer says eager FP8 (W8A8) can be slower than bf16 on diffusion GEMM shapes on GB10 because of unfused activation quantization, citing a measured figure
