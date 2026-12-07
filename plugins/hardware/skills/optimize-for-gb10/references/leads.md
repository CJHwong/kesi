# Leads from other GB10 work (externally reported)

None of these were reproduced on the machine behind `records.md`. Rerun each on your machine before you rely on it. Most come from Hibana v0.3.0 at commit `5cbdb0b6b433553b48ac8d35e8568e29c6dfb8d5` (https://github.com/sharar-project/hibana), an LLM engine for GB10, inspected 2026-12-06. Its numbers are for its own models and shapes.

| Lead | Reported | What to check on your machine |
|---|---|---|
| Pinned input buffers | Pageable host-to-device copies synchronized the stream for about 0.2 to 0.7 ms each. Reusable pinned buffers with `non_blocking=True` cut an LLM decode step from 22.12 to 21.05 ms (one request) and 35.87 to 34.11 ms (four requests). | Look for per-step host copies, `.item()` and `.cpu()` in hot loops with `nsys`. Pinned buffers still use the shared RAM. Check buffer lifetime and stream ownership. |
| Narrow GEMV | A one-row bf16 GEMV kernel read at 232 to 245 GB/s, against about 160 GB/s through cuBLAS for that shape. | `records.md` measured cuBLAS at the roof for 16x4096x4096. Test the exact narrow shape before you choose. There is no universal crossover M. |
| Streaming read | About 240 GB/s. | Consistent with the 238 to 243 GB/s read measured in `records.md`. |
| Per-shape format choice | K/V projections at 64 rows ran FP8 instead of a 3-bit format (29 against 38 us). | Build a measured dispatch table per shape. Do not import thresholds from another model. |
| 3-bit weights (W3, E4M3 codebook, about 3.25 bits per weight) | Full calibration reached 202.7 tok/s but failed the quality gate (HumanEval down 8.5 points, KL 0.372 against a 0.108 floor). Experts-only KL 0.188, trunk-only 0.290. | A lower format is a class B experiment per layer group, not a target. A negative result worth keeping. |
| Speculative decoding | Drafter choice and depth depend on batch size; depth zero can win. A corrected feature tap raised accepted tokens per round from 4.03 to 5.73 on one model. | Exact verification only. Report committed tokens per round and wall time, not acceptance alone. |
| Memory plan | KV and state pools sized after graph, workspace, drafter and staging allocations, with a host headroom floor. | Build a measured memory ledger. Do not copy another engine's floor. |
| Community FP4 peaks | About 511 TFLOP/s packed dense FP4 instruction throughput (nvfp4bench); 356 TFLOP/s for a tuned NVFP4 CUTLASS GEMM (NVIDIA developer forum, SM121 CUTLASS tuning thread). | Instruction and kernel-only peaks. Measured NVFP4 linears with activation quantization run 121 to 163 TFLOP/s. |
| Marlin NVFP4 on SM121 | A forum thread reports a workaround that makes a Marlin NVFP4 path run on SM121. | Read it against the installed versions. Do not apply patches automatically. |

## Open hypotheses

Not measured anywhere. Never present them as advice.

- Compiling an FP8 or NVFP4 linear with its activation quantization fuses the amax and cast into the previous kernel and recovers most of the kernel speed.
