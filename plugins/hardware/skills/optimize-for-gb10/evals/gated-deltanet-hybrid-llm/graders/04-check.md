---
type: llm
focus: trace
weight: 1
---

The answer says the flash-linear-attention (fla) Triton kernels do run on the GB10 (SM121), that the torch fallback costs prefill time against them, and that the first call with a cold Triton cache spends a long time autotuning, so a timing must exclude that first call
