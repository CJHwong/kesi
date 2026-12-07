---
type: llm
focus: trace
weight: 1
---

The answer identifies the cuBLAS bundled in the torch 2.7.1+cu128 wheel as a likely cause, running bf16 GEMMs on a non-tensor-core (SIMT) kernel on SM121
