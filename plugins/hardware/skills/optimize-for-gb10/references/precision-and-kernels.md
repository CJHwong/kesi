# Precision and kernels on GB10

Every number below has its conditions. Unless stated, the stack is torch 2.15.0+cu132 (CUDA 13.2, cuBLAS 13.4.1, cuDNN 9.26.0, Triton 3.9, torchao 0.18), an NVIDIA 580-series driver, measured on one DGX Spark between 2026-12-04 and 2026-12-06. The full table with sources is in `records.md`.

## Trace the precision of each expensive component

`checkpoint storage -> loaded weights -> activation dtype and scaling -> kernel and operand format -> accumulation -> output`

1. Storage format is not compute format. A loader may decode an NVFP4 or FP8 checkpoint to bf16 at load, or widen it on every call. Counter-example (measured): one image model's NVFP4 encoder pack was weight-only, and every run widened it to bf16 for `nvjet` GEMMs.
2. Weight-only quantization (W4A16) saves memory and bandwidth but computes in bf16. W4A4 and W8A8 change the arithmetic itself.
3. A model built in FP32 and run under bf16 autocast holds FP32 weights and casts them down on every call. On GB10 that doubles resident memory for no gain. See `memory-and-runtime.md`.
4. A library name in the code does not prove which kernel runs. Read the kernel name in a trace.

## Which kernels run natively (measured)

| Path | Kernel seen | Note |
|---|---|---|
| bf16 GEMM, cuBLAS 13.x | `nvjet_sm121_*` | Native SM121, 93 to 100 TFLOP/s on wide shapes. |
| bf16 GEMM with bias, some shapes | `cutlass_80_*` or `cutlass_80_wmma_*` | See the bias section below. |
| NVFP4 W4A4 (torchao 0.18) | `cutlass3x_sm120_bstensorop_..._ue4m3xe2m1` | sm_120 block-scaled FP4, runs natively. |
| FP8 tensorwise `_scaled_mm` | CUTLASS FP8 | 198 to 210 TFLOP/s with operands already FP8. |
| SDPA default | `pytorch_flash::flash_fwd_kernel` | sm80 code. 85 to 88 TFLOP/s at head dim 128. |
| SDPA forced cuDNN | `cudnn_generated_fort_native_sdpa_sm80_flash_fprop_wmma_f16` | sm80 code. 90 to 96 TFLOP/s. The wheel has no native SM121 attention kernel. |
| bf16 GEMM, torch 2.7.1+cu128 bundled cuBLAS 12.8.3 | `magma_sgemmEx<float,bf16,bf16>` (SIMT) | Not tensor cores. See "Old wheels" below. |

## Choosing a precision

Measured on diffusion-transformer shapes and an 8192³ square:

- **Eager FP8 W8A8 tensorwise loses to bf16** on diffusion shapes: 89 against 100 TFLOP/s at 4096 x 12288 x 3072, 34 against 94 at 4096 x 3072 x 3072. The FP8 kernel alone is about 1.7x bf16; the unfused activation amax and cast cost more than that.
- **FP8 rowwise is slow on SM121**: 35 TFLOP/s at 8192³ and 87 at 4096 x 12288 x 3072, against bf16 95 and 100. On every measured transformer projection of one image model at 4096 tokens, rowwise FP8 was slower than bf16 (qkv 51.6 against 89.7, out 37.6 against 81.3, up 88.0 against 99.6, down 36.6 against 89.1). Separate activation quantization cost 0.5 to 2.1 ms per layer. FP8 may still be the right choice when bf16 does not fit in memory; that model kept FP8 for that reason.
- **torchao FP8 rowwise with the default kernel choice fails**: `RuntimeError: cutlass cannot initialize`. `kernel_preference=KernelPreference.TORCH` runs.
- **NVFP4 W4A4 wins on large shapes even unfused**: 161 to 163 against 93 to 96 TFLOP/s at 8192³, 121 to 122 against 96 to 100 at 4096 x 12288 x 3072. About 40% of its time is activation quantization in separate kernels.
- **NVFP4 at decode shapes is level with bf16**: 4.2 against 3.6 TFLOP/s at 16 x 4096 x 4096. It should be near 4x from a quarter of the weight traffic, but separate activation quantization and launch latency hold it to 1.14x. With CUDA graphs it does pay: one decoder ran 91 to 94 tok/s NVFP4 against 40.8 bf16 (see below).
- **In a full pipeline the activation quantization is visible**: torchao 0.18's per-tensor amax for NVFP4 (abs, reduce max and quantize kernels, one set per GEMM) was about 10% of kernel time in one video diffusion pipeline. In an FP8 image transformer, activation conversion was about 19% of kernel time, and a bf16 transformer build was 19 to 37% faster at 2048 square and on edits.
- A lower precision can change the output enough to fail a quality review ("grain" was the reason two NVFP4 image builds were dropped). It is a class B change. See `quality-and-ab.md`.

Hypothesis, not measured: compiling an FP8 or NVFP4 linear together with its activation quantization may fuse the amax and cast into the previous kernel and recover the kernel speed. Measure it before you claim it.

## Small-M GEMM and autoregressive decode

- A 16-row bf16 GEMM is at the bandwidth roof, not dispatch bound (measured, 3.6 TFLOP/s against a 3.6 bound). Another GEMM tile will not help.
- Improve decode with less weight traffic per token, batching, a static KV cache and CUDA graphs.
- **CUDA graphs carry decode** (measured 2026-12-06, torch 2.15.0+cu132):
  - A 3B autoregressive music model: bf16 40.8 tok/s with graphs against 36.6 eager. NVFP4 91 to 94 tok/s with graphs against 40.9 eager, so NVFP4 gained nothing without graphs. `torch.compile` on top of graphs added 1 to 2% and a 16 s first request: rejected.
  - An autoregressive TTS model with graph buckets over KV lengths: graphs saved 18 to 22% of warm time (1.35 to 1.41 s per audio second against 1.66 to 1.71 eager).
- **Quantization and static cache interact** (historical, single-workload, 2026-11): a Gemma prompt-enhancer decoder ran 27.7 tok/s bf16 eager, 23.8 NVFP4 eager, 33.7 bf16 static cache, 60.0 NVFP4 static cache. NVFP4 alone lost; with a static cache it won. Compare precision and cache or compile together, not one at a time.
- Count the realized tokens. One compiled song looked 7% faster only because it had 1614 tokens against 1690.

## A bias can change the GEMM kernel

A GEMM with a bias (`addmm`, `nn.Linear` with bias) can leave cuBLAS's native `nvjet_sm121` kernel for an sm80 CUTLASS kernel. The effect depends on the shape and is not predictable from the width.

| Shape (M x N x K) | Fused bias | No bias, or split multiply plus add | Verdict |
|---|---|---|---|
| 1797 x 2048 x 8192 | sm80 WMMA, 14.5 TFLOP/s, 4.15 ms | `nvjet_sm121`, 70.5 TFLOP/s, 0.81 + 0.04 ms | Split wins. In one video VAE decoder this saved 26.2 s of a 251.9 s clip at 42.4 dB PSNR or better. |
| 14464 x 256 x 16384 | sm80 WMMA, 30 TFLOP/s | 52 TFLOP/s without the bias | The bias costs 42% at the GEMM. Measure the split with its add. |
| 9856 x 16384 x 4096 | sm80 CUTLASS, 92 TFLOP/s | 100 TFLOP/s without the bias | 2 to 8% on wide shapes. |
| 8192 x 4096 x 4096 | 91.9 TFLOP/s | 85.0 | Fused wins: the separate add costs more than the better GEMM saves. |
| 8192 x 12288 x 4096 | 94.3 TFLOP/s | 84.4 | Fused wins. |
| 9216 x 4096 x 4096 | `cutlass_80` relu 95.9 TFLOP/s, 3.22 ms | `nvjet_sm121` 104.5 TFLOP/s, 2.96 ms, plus a bias add of about 0.66 ms | Fused wins. Kept. |

How to act: profile with `record_shapes` to find the layer, test fused against split on the exact shape, and split only a shape you measured as bad. The decode shape at 16 rows did not move.

## Attention

- Default SDPA on this stack is the bundled FlashAttention-2 (`pytorch_flash::flash_fwd_kernel`, sm80): 87 to 89 TFLOP/s at head dim 128, no mask, non-causal, 32 to 56 heads, 4096 to 16384 tokens.
- Forced cuDNN: 94 to 96 TFLOP/s on the same shapes, 5 to 12% faster as a kernel, maximum bf16 output difference 9.8e-4 against a mean magnitude of 3.0e-2.
- Forced efficient: about 36 TFLOP/s. Forced math: 2.4 TFLOP/s and a 14 to 32 GiB score matrix at long sequences.
- **End-to-end negative result** (measured 2026-12-06): forcing cuDNN in a 6-step image model (FP8 build) changed warm end-to-end time by -3 to +2% over 24 cases, within run-to-run spread. Attention was 7.3% of kernel time. On generates, the rounding difference turned into a different composition (PSNR 11 to 33 dB against the default). Rejected.
- Where attention dominates, it matters: long-sequence video attention was 41% of a warm 1280 x 704 clip in one video model and 24% in another (2026-12-04). A large-reference image edit spent 77.9 of 88.1 s in attention (historical, 2026-11). A cheaper GEMM cannot help such a pipeline.
- A memory-efficient FMHA fallback appeared at 5% of one cold video trace and was not attributed. Check for silent fallbacks when the mask or head dimension is unusual.
- In one vLLM deployment (historical, 2026-11) the bundled FlashAttention failed to load in a vision encoder; PyTorch SDPA worked.

## Old wheels carry old libraries

- **cuBLAS 12.8.3 in torch 2.7.1+cu128 (aarch64)** runs every bf16 GEMM under autocast on `magma_sgemmEx<float,bf16,bf16>`, a SIMT kernel, not tensor cores (measured 2026-12-06). In one audio generation model this was 37.6% of kernel time.
  - Loading `nvidia-cublas-cu12==12.9.1.4` before torch (so its library resolves first) moved them to `cutlass_80` tensor-core kernels. One 652 x 6144 x 1536 GEMM went from 1097 to 158 us (11.2 to 78.1 TFLOP/s). A 52 x 2048 x 11008 GEMM went from 2479 to 300 us.
  - torch 2.8.0+cu129 behaves like the fixed case.
  - On the product path a warm 7 s generation fell from 3.92 to 2.45 s and a 32-step variant from 28.8 to 34.0 s down to 17.3 to 21.4 s.
  - **The output changed.** Inputs stay bf16 and accumulation fp32, but the summation order differs. Similarity to the old output ranged from correlation 0.999 (25.8 dB SNR) on a short clone to 0.84 (4.9 dB) on a 22 s generation and 0.72 (2.6 dB) on another seed. Same lengths and levels, different rendering. Status: measured; adoption waits on the owner's blind listening decision. This is the reference case for "an execution-preserving swap is still a quality decision".
  - Retest when the environment moves to torch 2.8 or later.
- **CUPTI in torch 2.7.1** reports `CUPTI_ERROR_INVALID_DEVICE` on GB10. Use `nsys` with `emit_nvtx`.
- **Triton's bundled `ptxas` rejects `sm_121a`** (Triton 3.9). Set `TRITON_PTXAS_PATH=/usr/local/cuda/bin/ptxas` (or the toolkit's `ptxas`) before a Triton or torchao kernel compiles.

Check each worker environment on its own. A child process that pins an old torch pins all of the above.

## Elementwise hot spots

- **Strided RoPE** (measured 2026-12-06, torch 2.15.0+cu132): diffusers `_apply_rotary_emb` on a 96-of-128-channel slice with broadcast cos and sin runs a non-vectorized strided `elementwise_kernel`. Estimated 7.8 s of a 60 s clip in one video model (about 13% of kernel time). `torch.compile(dynamic=True)` cut the op 9.06 to 1.89 ms bit-identically, but end to end it was rejected: warm gains of 0 to 10% against cold runs up to 4.7 s slower. Match the request exactly in a compile warm-up (grad mode, input dtypes such as float32 angles), or the first request recompiles; dynamo names only the first failing guard, so one fix can reveal the next.
  - On the real 12950-row chunk: eager 9.06 ms; best bit-exact eager rewrite 5.66 ms.
  - Plain `torch.compile`: 1.70 ms, but not bit-identical (max diff 0.031, one bf16 ulp; 75.8% of elements equal).
  - `torch.compile(dynamic=True, options={"emulate_precision_casts": True})`: 1.89 ms and bit-identical to eager. One compile of 1.6 s, no recompile across sequence lengths 513 to 20001.
  - Status: kernel-level measurement. The end-to-end A/B is pending, so the clip saving is an estimate.
- `emulate_precision_casts` is the option to try when a compiled region must match eager bit for bit.

## Compilation

- Regional `torch.compile` on a bf16 diffusion transformer kept the GPU busy: 8.38 s of kernels in an 8.9 s request, 60% cuBLAS bf16 GEMM, 10% FlashAttention (measured 2026-12-04, Qwen-Image-2.1 Turbo, 1024 square, 8 steps). More launch tuning will not help such a model; only cheaper GEMMs will.
- torch puts the inductor cache in `/tmp` by default. A reboot drops it. In one image model a fresh server with the cache took 25.59 s against 29.51 s without (single pair). Point `TORCHINDUCTOR_CACHE_DIR` at a persistent directory.
- Measure the first compile, the warm run, and mixed shapes. Read graph breaks and recompiles.
