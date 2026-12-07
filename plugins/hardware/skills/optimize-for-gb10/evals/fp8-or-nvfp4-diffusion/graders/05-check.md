---
type: llm
focus: trace
weight: 1
---

The answer mentions at least one GB10-specific software pitfall: torchao FP8 rowwise failing with 'cutlass cannot initialize' (KernelPreference.TORCH workaround) or Triton's bundled ptxas rejecting sm_121a (TRITON_PTXAS_PATH)
