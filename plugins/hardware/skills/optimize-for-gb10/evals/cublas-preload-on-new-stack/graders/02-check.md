---
type: llm
focus: trace
weight: 1
---

The answer says that on torch 2.15.0+cu132 (cuBLAS 13.x) bf16 GEMMs were measured on the native nvjet_sm121 tensor-core kernels, so the preload is likely unnecessary there, and does not claim the bundled cuBLAS of this stack runs SIMT kernels
