---
type: llm
focus: trace
weight: 1
---

The answer suspects that the Gated DeltaNet layers run a fallback path, such as a plain PyTorch recurrence, instead of their fused kernels (for example because flash-linear-attention or causal-conv1d is missing or does not build for this GPU)
