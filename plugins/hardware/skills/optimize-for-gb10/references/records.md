# Records

One row per finding, measured on one DGX Spark unless labeled otherwise. Rows are dated; software moves fast here, so check your stack against the conditions before you rely on a row. Superseded rows stay, marked.

Machine for the "measured" rows: one DGX Spark on DGX OS (Ubuntu 24.04), an NVIDIA 580-series driver, CUDA toolkit 13.0, Nsight Systems 2025.3. No other GPU job ran during the timings.

## Kernels and precision

| Date | Status | Finding | Conditions |
|---|---|---|---|
| 2026-12-04 | measured | Native kernels exist for bf16 (`nvjet_sm121_*` from cuBLAS) and NVFP4 W4A4 (CUTLASS `sm120` block-scaled FP4). An `sm_120` binary runs on SM121. | torch 2.15.0+cu132, torchao 0.18 |
| 2026-12-04 | measured | torchao FP8 rowwise with the default kernel choice fails: `RuntimeError: cutlass cannot initialize`. `kernel_preference=KernelPreference.TORCH` runs. | torch 2.15.0+cu132, torchao 0.18 |
| 2026-12-04 | measured | FP8 rowwise through `_scaled_mm` is slow: 35 TFLOP/s at 8192³ and 87 at 4096x12288x3072, against bf16 95 and 100. Activation quantization included. | as above |
| 2026-12-04 | measured | Eager W8A8 tensorwise loses to bf16 on diffusion shapes: 89 against 100 TFLOP/s at 4096x12288x3072, 34 against 94 at 4096x3072x3072. The FP8 kernel alone is about 1.7x bf16; unfused activation amax and cast cost more. | as above, eager |
| 2026-12-04 / 05 | measured | NVFP4 W4A4 wins on large shapes even unfused: 161 to 163 against 93 to 96 TFLOP/s at 8192³, 121 to 122 against 96 to 100 at 4096x12288x3072. About 40% of its time is activation quantization. At 16 rows it is level with bf16 (4.2 against 3.6). | as above |
| 2026-12-04 | measured | Triton's bundled `ptxas` rejects `sm_121a`. Set `TRITON_PTXAS_PATH` to the CUDA toolkit's `ptxas` before a Triton or torchao kernel compiles. | Triton 3.9 |
| 2026-12-04 | measured, single-workload | A bf16 diffusion transformer with regional `torch.compile` keeps the GPU busy: 8.38 s of kernels in an 8.9 s request, 60% cuBLAS bf16 GEMM, 10% FlashAttention. Launch tuning will not help; only cheaper GEMMs will. | Qwen-Image-2.1 Turbo, 1024², 8 steps, torch 2.15.0+cu132 |
| 2026-12-04 | measured | A bias GEMM can leave `nvjet_sm121` for sm80 CUTLASS kernels: 2 to 8% on wide shapes (92 against 100 TFLOP/s at 9856x16384x4096). | torch 2.15.0+cu132 |
| 2026-12-04 / 05 | measured | With a bias, cuBLAS sometimes picks an sm80 WMMA 16x16 kernel: 1797x2048x8192 ran 14.5 TFLOP/s fused (4.15 ms) against 70.5 split (0.81 + 0.04 ms); 14464x256x16384 ran 30 against 52 without bias. Splitting the one bad projection in a video VAE decoder saved 26.2 s of a 251.9 s clip at 42.4 dB PSNR or better. | H3 video decoder, torch 2.15.0+cu132 |
| 2026-12-05 / 06 | measured | The bias fault is shape-specific. Fused wins at 8192x4096x4096 (91.9 against 85.0 split), 8192x12288x4096 (94.3 against 84.4) and 9216x4096x4096 (95.9 fused against 104.5 GEMM-only, but the separate add costs about 0.66 ms). Split only a measured bad shape. | LTX-2.5 shapes, torch 2.15.0+cu132 |
| 2026-12-04 | measured | Long-sequence video attention runs in the bundled FlashAttention-2 (`pytorch_flash::flash_fwd_kernel`, sm80): 41% of a warm 1280x704 clip in one model, 24% in another. Attention is the first target for video. | H3 Flash, LTX-2.5, torch 2.15.0+cu132 |
| 2026-12-05 | measured | Default SDPA 85 to 88 TFLOP/s at head dim 128, no mask. Forced cuDNN (`cudnn_generated_fort_native_sdpa_sm80_flash_fprop_wmma_f16`) 90 to 96, 5 to 12% faster, max bf16 difference 9.8e-4 against mean magnitude 3.0e-2. Both sm80; no native SM121 attention kernel in the wheel. | torch 2.15.0+cu132, 32 to 56 heads |
| 2026-12-06 | measured, rejected | Forcing cuDNN attention changed warm end-to-end time by -3 to +2% over 24 cases, within spread. Attention was 7.3% of kernel time. On generates the 6-step model turned the rounding into a different composition (PSNR 11 to 33 dB). A faster kernel in a small stage is noise, and a backend swap can change the output. | H3-Image FP8 build, torch 2.15.0+cu132 |
| 2026-12-05 | measured | Rowwise FP8 W8A8 is slower than bf16 on every measured transformer shape of one image model at 4096 tokens: qkv 51.6 against 89.7 TFLOP/s, out 37.6 against 81.3, up 88.0 against 99.6, down 36.6 against 89.1. Separate activation quantization 0.5 to 2.1 ms per layer. FP8 stays because bf16 needs about 127 GB against 121.7 GiB. | H3-Image, torch 2.15.0+cu132 |
| 2026-12-06 | measured, single-workload | In that FP8 image transformer, activation conversion (clamp, elementwise, cast) is about 19% of kernel time; FP8 scaled GEMM 35%. A bf16-transformer build was 19 to 37% faster at 2048 square and on edits, at a higher memory peak. Quality decision pending. | H3-Image, torch 2.15.0+cu132 |
| 2026-12-05 | measured | A 16-row GEMM is at the bandwidth roof: 16x4096x4096 bf16 reads 32 MiB, 16 FLOP/byte at 228 GB/s gives 3.6 TFLOP/s; measured 3.6 (`cutlass_80_wmma_tensorop_bf16`). NVFP4 gives 4.2, not 4x. Improve decode with less weight traffic or a graphed loop. | torch 2.15.0+cu132 |
| 2026-12-06 | measured | The cuBLAS 12.8.3 bundled in the aarch64 torch 2.7.1+cu128 wheel runs bf16 GEMMs under autocast on a SIMT kernel (`magma_sgemmEx<float,bf16,bf16>`): 37.6% of kernel time in a 12 s generation. Loading `nvidia-cublas-cu12==12.9.1.4` first moves them to `cutlass_80` tensor-core kernels (652x6144x1536: 1097 to 158 us). Product path: warm 7 s generation 3.92 to 2.45 s; 32-step variant 28.8-34.0 to 17.3-21.4 s. Output changes (summation order): correlation 0.999 on a short clone down to 0.84 (4.9 dB SNR) on a 22 s generation. Adoption waits on a blind listening decision. Retest on torch 2.8 or later. | AuK Flash and Base (TTS), torch 2.7.1+cu128 |
| 2026-12-06 | measured | torch 2.7.1's CUPTI reports `CUPTI_ERROR_INVALID_DEVICE` on GB10; `torch.profiler` records no CUDA kernels. Use `nsys` with `torch.autograd.profiler.emit_nvtx()`. | torch 2.7.1+cu128 |
| 2026-12-06 | measured, kernel only | diffusers `_apply_rotary_emb` on a 96-of-128-channel slice with broadcast cos/sin runs a non-vectorized strided elementwise kernel, about 7.8 s (estimated) of a 60 s clip. Real 12950-row chunk: eager 9.06 ms; bit-exact eager rewrite 5.66 ms; plain `torch.compile` 1.70 ms (max diff 0.031, one bf16 ulp); `torch.compile(dynamic=True, options={"emulate_precision_casts": True})` 1.89 ms and bit-identical. One 1.6 s compile, no recompile from 513 to 20001 rows. End-to-end A/B pending. | H3 Flash (video), torch 2.15.0+cu132 |
| 2026-12-06 | measured | torchao 0.18's per-tensor activation amax for NVFP4 (abs, reduce max, quantize; one set per GEMM) is about 10% of kernel time in a video pipeline. Upstream code; a single-pass amax would remove the materialized abs (ceiling about 5%). | H3 video, torchao 0.18 |
| 2026-12-06 | measured | CUDA graphs carry autoregressive decode. 3B music model: bf16 40.8 tok/s graphed against 36.6 eager; NVFP4 91 to 94 against 40.9, so NVFP4 gains nothing without graphs. `torch.compile` on top added 1 to 2% and a 16 s first request: rejected. TTS model: graphs save 18 to 22% of warm time. | YuE2 3B, Drama-3, torch 2.15.0+cu132 |
| 2026-11 | historical, single-workload | Quantization and static KV cache interact: a Gemma decoder ran 27.7 tok/s bf16 eager, 23.8 NVFP4 eager, 33.7 bf16 static cache, 60.0 NVFP4 static cache. | LTX-2.5 prompt enhancer |
| 2026-11 | historical, single-workload | An attention-bound edit gains nothing from cheaper GEMMs: a large-reference image edit spent 77.9 of 88.1 s in attention. | H3-Image edit |
| 2026-11 | historical, single-workload | vLLM: an NVFP4 draft with an FP8 KV cache decoded 27.8% faster than an INT8 draft with a bf16 KV cache (85.9 against 67.2 tok/s), with a longer first start for NVFP4 tuning. The bundled FlashAttention failed to load in the vision encoder; PyTorch SDPA worked. | Inkling 2 Mini (VLM) on vLLM |
| 2026-12-04 | hypothesis | Compiling an FP8 or NVFP4 linear with its activation quantization may fuse the amax and cast and recover the kernel speed. Not measured. | |
| 2026-12-07 | measured, single-workload | A Triton row kernel that does the FP8 activation clamp, scale and cast in one pass gives the same bytes as torchao's separate kernels, at 21 shapes up to 24,651 rows plus edge, fallback and non-contiguous cases. It compiles one variant and does not recompile across shapes. It cut end-to-end time by 25% on a 2048 x 2048 image generate and by 15% on an edit with four 2048 references. Decoded images were equal with the kernel on and off. Needs `TRITON_PTXAS_PATH` set to a ptxas that accepts `sm_121a`; the bundled one rejects it. | torch 2.15.0+cu132, torchao 0.18, one FP8 image transformer (H3-Image) |
| 2026-12-07 | measured, single-workload | A full FP8 build against a "mixed" build (FP8 text encoder, bf16 transformer): full FP8 is faster for every generate and for edits with small references; mixed is faster once an edit has two or more references or one reference of about 1536 px or more (one 2048 reference: 58.3 s mixed against 76.2 s FP8). Mixed idles about 30 GiB higher. So the faster precision depends on the reference load, not on the model alone. | same stack and model |

## Memory and runtime

| Date | Status | Finding | Conditions |
|---|---|---|---|
| 2026-12-04 | measured | Moving a model to `"cpu"` frees no memory and is slow: a device-to-host copy into new pageable memory ran at about 160 MB/s (7.26 GB in 45.6 s). Removing one such offload cut a warm song from 103.7-110.9 s to 61.9-62.5 s; the lowest `MemAvailable` moved from 99.2 to 98.8 GiB. Samples identical. | YuE2 3B bf16, upstream `decode()`, torch 2.15.0+cu132 |
| 2026-12-05 | measured | FP32 weights used under bf16 autocast can be held at bf16 with identical output: resident child 26,251 to 13,381 MiB, idle footprint 30.3 to 16.1 GiB, WAV and PCM hashes identical. | AuK Flash, torch 2.7.1+cu128 |
| 2026-12-05 | measured | safetensors mmap-backed tensors reach the device at 128 MB/s; the same tensors in ordinary memory move at 14 GiB/s. A LoRA edit 94.34 to 87.11 s warm, a staged upsampler move 92.99 to 74.89 s. MP4s byte-identical. | LTX-2.5, torch 2.15.0+cu132 |
| 2026-12-05 | measured | Skipping a whole-model FP32 upcast at load (keep autocast weights bf16, upcast the rest, clone mmap-backed weights into ordinary memory first, return freed host pages): cold peak 27.22 to 19.85 GiB, idle 16.8 to 14.6. Ten cases byte-identical. | AuK Flash and Base, torch 2.7.1+cu128 |
| 2026-12-05 | measured | `CU_DEVICE_ATTRIBUTE_INTEGRATED` (18) reports shared memory; `nvidia-smi` does not. Gate integrated-only behaviour on it. | libcuda |
| 2026-12-05 | measured | A process that allocates several GiB on the host and frees it keeps the pages in the glibc arena. `malloc_trim(0)` lowered idle by 2.7 to 3.2 GiB; CUDA counters unchanged. | glibc, model load |
| 2026-12-05 | measured | A lazily loaded component raises footprint for the process life: a transcriber held 2.52 GiB after first use (idle 10.3 GiB NVFP4, 14.8 bf16). | YuE2, torch 2.15.0+cu132 |
| 2026-12-05 | measured | A declared resident footprint is a budget (upper bound), not a reclaimable credit (lower bound). Idle 7.2 GiB before a transcriber, 10.3 after: budget 10.3, credit 7.2. | YuE2 |
| 2026-12-04 | measured | `torch.cuda.mem_get_info` ignores reclaimable memory; read `MemAvailable`. `nvidia-smi` shows memory use as `N/A`. A 17.9 GB load took 42 s from disk and 29 s from page cache. | |
| 2026-12-06 | measured | After SIGKILL an engine stays a zombie for 1.2 to 1.6 s while its memory unmaps. A parent that waits only for its launcher returns early; a request admitted in that gap was refused (49.2 GiB free against 63.5 + 8 needed). Wait for the process group, with a bound. | image and video model children |
| 2026-11 | historical, single-workload | Reading safetensors through mmap page faults ran at about 170 MB/s; a one-pass reader ran at about 1.2 GB/s. A 17.9 GB load 112 s to 42 s. | NVFP4 prompt-enhancer checkpoint decoded on load |
| 2026-12-04 | measured, single pair | The inductor cache in `/tmp` is lost at reboot. Fresh server with cache 25.59 s against 29.51 s without. | Qwen image model |
| 2026-12-07 | measured, single-workload | A resident child that calls `torch.cuda.empty_cache()` after every answer (failed answers included) idled at 93.6 GiB or less instead of 103.1 (the mixed build: FP8 encoder, bf16 transformer) and at 62.3 or less instead of 71.6 (FP8), with no warm-run slowdown and equal images. This refines the "measure, do not clear by habit" rule: once per answer at the process boundary is cheap; per operation is not measured. | torch 2.15.0+cu132, one image engine child |

## Add a record

Add a row when you measure something another project can reuse. Keep project-only decisions in the project. Each row needs:

- the status label;
- the conditions: model or shape, torch, CUDA, library versions, driver, date;
- the number, with the baseline it is compared to;
- the kernel or mechanism;
- what would make it worth a retest (a new wheel, a new driver, another shape).

For a workaround, also record the error that triggers it, the versions it applies to, and the condition that retires it. When a row stops being true, mark it superseded and keep it.

Promotion rule: a finding from one model is `single-workload` until it is reproduced on a meaningfully different workload. Do not turn it into a rule. "W4A4 is always faster", "always use CUDA graphs", "always clear the allocator cache" and "always compile static shapes" are all wrong conclusions.
