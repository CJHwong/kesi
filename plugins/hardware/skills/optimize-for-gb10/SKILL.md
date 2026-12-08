---
name: optimize-for-gb10
description: Make ML inference (image, video, audio, music, LLM) faster or leaner on NVIDIA GB10, the DGX Spark. Covers hardware limits, diagnosis, precision and kernel dispatch on SM121, unified-memory loading, fair A/B tests, and labeled records of wins and losses. Use it when someone asks to make a model faster on a DGX Spark, optimize inference on GB10, explain why a model is slow or runs out of memory on the Spark's unified memory, pick a precision (bf16, FP8, NVFP4) for GB10, debug an SM121 / sm_121 kernel, cuBLAS, Triton, attention or linear-attention path there, build a CUDA extension for it, or work around a profiler or counter error on it (Nsight Compute `ERR_NVGPUCTRPERM`, a CUPTI error, a trace with no kernels). Also use it when someone compares a DGX Spark with another GPU ("it was fast on my H100"). Do not use it for Apache Spark or PySpark, for work that targets only other GPUs (H100, A100, B200, RTX, Jetson), or for generic CUDA work that does not target GB10.
---

# Optimize ML inference on GB10 (DGX Spark)

GB10 looks like a Blackwell GPU, but three facts change most decisions:

1. CPU and GPU share one 128 GB LPDDR5X pool at 273 GB/s (official). Memory moves that help a discrete card free nothing here, and every process, page cache and allocator pool counts against the same pool.
2. The GPU is compute capability 12.1 (SM121). It is not SM100 (data-center Blackwell). Many wheels ship no `sm_121` target and run `sm_120` or `sm_80` kernels. An `sm_120` binary loads and runs on SM121, and the torch 2.15.0 wheel's `arch_list` has no `sm_121` entry (both measured), so a build or a wheel without `sm_121` is not by itself the fault. A binary that runs is not proof that it is the fast one: read the kernel name in an Nsight Systems or profiler trace. Which kernel runs decides the speed, not the dtype in the code.
3. Measured practical ceilings sit far below the marketing peaks: about 228 GB/s copy, 243 GB/s read, 93 to 97 TFLOP/s dense bf16 GEMM. The "1 PFLOP" figure is sparse FP4. Never compare an application against it.

## When the user compares with another GPU

If the user reports a result from an H100, A100, B200, RTX card or any other GPU, read `references/hardware.md` before you answer. Name the difference that explains the result: one 273 GB/s (official) unified memory pool shared with the CPU, against a data-center card's own HBM, which the other card's specification gives at many times that rate; SM121 kernels, not SM90 or SM100 ones; an `sm_90` or `sm_100` binary that does not run here. Do not carry a ratio or a setting from the other card over to GB10.

Say that GB10 is SM121 (compute capability 12.1), not SM100: a B200 is data-center Blackwell, and its kernels, figures and settings do not apply here. Quote only these GB10 figures, or label a number as your own estimate: 273 GB/s memory bandwidth (official), about 228 to 243 GB/s measured, 128 GB unified memory, 48 SMs, 93 to 100 TFLOP/s dense bf16 GEMM (measured). The "1 PFLOP" figure is sparse FP4.

## Evidence labels

Every number in this skill carries one of these labels. Keep them when you repeat a number.

- **official**: NVIDIA documentation.
- **measured**: measured on one DGX Spark, with the date and the software versions given.
- **single-workload**: measured on one model or one shape. Test it before you apply it to another.
- **historical**: from a project's older records. Rerun it before you rely on it.
- **externally reported**: another project or the community on GB10. Rerun it before you rely on it.
- **hypothesis**: not measured. Never present it as advice.

The records are a map of where to look, not a set of settings to copy. Software versions move fast on this platform; check that your stack matches a record's conditions before you lean on it.

## Safety on a shared GB10

A GB10 is usually shared by several projects and has one GPU. Unsafe measurement wastes other people's work and gives wrong numbers.

1. Before any GPU run, list the GPU users: `nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv`. Also read the process list. A lock file does not prove the GPU is free.
2. Run one GPU job at a time. A timing taken next to another GPU job is invalid. Discard it and measure again.
3. Do not stop a service you did not start. Ask its owner.
4. Kill only the pid you started. Never `pkill -f` a pattern: module names such as a pipeline entry point appear in other people's command lines too.
5. Do not change clocks, power limits, drivers, firmware, or GPU performance-counter permissions (`ERR_NVGPUCTRPERM` is a permission the owner controls).
6. Do not drop the page cache machine-wide. For a cold load, evict only a file you own and verify it (see `references/diagnosis.md`).
7. If you cannot get the GPU, do the static work (trace, dispatch inventory, experiment plan) and mark every runtime claim as unverified.

## Workflow

Follow this order. Each step decides whether the next one is worth doing.

1. **Health.** Record the GPU clock, temperature, power, throttle reasons, other GPU jobs and `MemAvailable`. Read the clock and power under load with the load health check, not at idle. A slow run on an unhealthy or busy machine says nothing about the code. See `references/diagnosis.md`.
2. **Environment per worker.** Record torch, CUDA, cuBLAS, cuDNN, Triton and the `arch_list` in the interpreter that actually runs the model. A child process that pins an older torch also pins the cuBLAS, cuDNN and CUPTI bundled in that wheel. Several measured faults live there.
3. **End to end.** Time the real request on the product path. Separate cold process, model load, first compile, and warm runs. Count the realized output (tokens, frames, audio seconds).
4. **Stages.** Find the stage that takes most of the time: load, encode, denoise or decode, VAE or codec, export.
5. **Kernels**, only inside the dominant stage. Use Nsight Systems for the timeline and kernel names. Name the kernel that runs for each hot GEMM and attention call. See `references/precision-and-kernels.md`. Nsight Compute counters often need a permission you do not have (`ERR_NVGPUCTRPERM`): run `ncu --query-metrics` before you plan on SM, memory, occupancy or stall metrics, and bound the kernel's share (step 6) before deeper kernel work.
6. **Bound it.** Apply Amdahl's law. A 2x faster kernel in a 10% stage saves 5%. Compare a small-M GEMM against weight bytes divided by measured bandwidth.
7. **Classify the change** before you test it (class A, B or C). See `references/quality-and-ab.md`.
8. **A/B on the product path**, one variable per run, alternating runs, fixed seeds, with the acceptance criteria written before the run.
9. **Quality gate.** A kernel or library swap can change the output. If it does beyond rounding on real workloads, it is a quality decision for the owner, with a blind comparison.
10. **Record** the result, win or loss, with its conditions and label. See `references/records.md` for the format.

## Durable lessons

Most of these held on several workloads; the ones from a single model say so. The records file has the numbers and conditions.

- **Storage format is not compute format.** An FP8 or NVFP4 checkpoint may widen to bf16 at load or per call. Read the kernel name in a trace.
- **Moving weights to the CPU frees nothing.** Look for `.to("cpu")`, `offload`, `low_vram` and `device_map` paths written for discrete GPUs. On GB10 they cost time and save almost no memory.
- **Memory-mapped tensors reach the device slowly.** Copy each tensor out of the map (`.clone()`) before the device move. A buffered `read()` loader also avoids the slow copy, but it read 4 to 5x slower than the map on a verified cold cache.
- **Activation quantization often eats the low-precision gain.** Unfused amax and cast kernels made eager FP8 lose to bf16 on diffusion shapes, and they cost about 10% of kernel time in one NVFP4 video pipeline.
- **Autoregressive decode is bandwidth and launch bound.** Static KV cache plus CUDA graphs is the lever. NVFP4 gained nothing without graphs in one measured decoder. Profile prefill and decode apart: a format that wins decode can lose prefill (int4 weight-only), and a static cache can change a hybrid-attention model's tokens.
- **A faster kernel in a small stage is noise.** Forced cuDNN attention was 5 to 12% faster as a kernel and made no end-to-end difference in a pipeline where attention was 7% of kernel time. Decide such a swap with the step 8 A/B on the real product path, not with a kernel benchmark.
- **Measure memory from `MemAvailable`.** Take the drop from a baseline in `/proc/meminfo`. `nvidia-smi` shows memory use as `N/A` on GB10, and `torch.cuda.mem_get_info` can under-read, because it ignores reclaimable memory.
- **Linear-attention kernels run on SM121.** The `fla` Triton kernels for Gated DeltaNet ran on GB10 and matched the torch fallback, which a missing package selects quietly. The fallback cost 370 ms of prefill at 2469 tokens in one model. The first call in a cold Triton cache spent 32.7 s autotuning, so exclude it from a timing.
- **An execution-preserving swap can still change the output.** A cuBLAS upgrade and an attention backend swap both changed outputs on few-step or long autoregressive models. Treat that as a quality decision.
- **Old wheels carry old libraries** (single-workload). The cuBLAS 12.8.3 bundled in torch 2.7.1+cu128 ran bf16 GEMMs on a SIMT kernel (`magma_sgemmEx`) on GB10 in one audio model. Its CUPTI cannot see the device. The fix was to load a newer cuBLAS first (`nvidia-cublas-cu12` 12.9.1.4) or move to torch 2.8 or later; verify the kernel name in a trace afterwards. Those results hold for that stack: check that the user's stack matches before you apply them. On torch 2.15.0+cu132 (cuBLAS 13.x), bf16 GEMMs ran on the native `nvjet_sm121` tensor-core kernels, so the preload is likely unnecessary there.

## Reference files

Read the file that matches the question. Do not load all of them.

| File | Read it when |
|---|---|
| `references/hardware.md` | You need the official specification, the measured ceilings, or the device limits (SMs, L2, shared memory). The user compares GB10 with another GPU. |
| `references/diagnosis.md` | You start an investigation, need profiler commands, hit a profiler or counter permission error, need to measure memory correctly, or need a cold load on a shared machine. |
| `references/precision-and-kernels.md` | You choose bf16, FP8 or NVFP4, check GEMM or attention dispatch, compile, or graph capture. You build a custom extension, mix CUDA 12 and 13 libraries, suspect an emulated or SIMT path, or run a linear-attention (Gated DeltaNet) model. |
| `references/memory-and-runtime.md` | Load time, OOM, residency, offload, admission budgets, or cancellation and memory reclaim. |
| `references/quality-and-ab.md` | You plan an A/B, classify a change, or must decide whether an output change is acceptable. |
| `references/records.md` | You need a measured number, a negative result, or the format to add a new record. |
| `references/leads.md` | You want ideas from other GB10 projects. Every item there is unverified. |
| `references/sources.md` | You need the official documentation or tool references. |

## Report shape

When you report findings, give for each one: the status label, the conditions (model or shape, versions, date), the number, the mechanism, and what would make it worth a retest. Report losing results too. A negative result saves the next person a day.

When you advise from the records rather than from a new measurement:

- Carry the label and the shape with the number. A ratio measured on an 8192³ square is not a ratio for a diffusion shape.
- Do not turn a single-workload result into a rule ("never use FP8 on GB10"). Say what was measured, and what the user should measure on their own shapes.
- Keep hypotheses and externally reported items out of the recommended steps. List them apart as untested ideas.
- If you add your own threshold or estimate, say it is yours.
- A record is not your run. Attribute it with its date and model: "a record measured on 2026-12-06 in a 6-step image model". Write "I measured" or "I ran" only for a run you made in this session.
