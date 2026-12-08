---
type: llm
focus: trace
weight: 1
---

The answer mentions that on some measured shapes the fused bias wins because the separate add costs more than the better GEMM saves (for example 8192 x 4096 x 4096 at 91.9 fused against 85.0 split TFLOP/s)
