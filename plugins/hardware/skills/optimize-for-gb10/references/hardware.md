# GB10 hardware

## Official specification

Source: NVIDIA DGX Spark hardware, release notes and known-issues pages (see `sources.md`), checked 2026-11-25.

| Item | Value | What it means for the work |
|---|---|---|
| GPU | Blackwell, 5th generation Tensor Cores, 6,144 CUDA cores | torch reports compute capability 12.1 (SM121). The NVIDIA hardware page states no capability. |
| CPU | 20 Arm cores (10 Cortex-X925, 10 Cortex-A725) | Use aarch64 wheels. CPU work (preprocessing, media encode) competes with the GPU for memory bandwidth. |
| Memory | 128 GB LPDDR5X, unified, 256-bit, 273 GB/s | CPU and GPU share capacity and bandwidth. Weights, page cache and every process count against one pool. |
| FP4 | "up to 1 PFLOP at FP4 precision with sparsity" | A sparse peak. Dense FP4 and bf16 are far lower. Never compare an application against it. |
| Power | GB10 SoC TDP 140 W, 240 W external supply | Neither figure is a GPU power cap. |
| Video | 1 NVENC, 1 NVDEC | One hardware encoder for every process on the machine. |

Other OEM GB10 machines may differ. Read the device properties of the machine in front of you.

## SM121 is not SM100

- Do not assume an SM100 `tcgen05` path or an SM100 tile size works here. Test it.
- An `sm_120` binary loads and runs on SM121 (measured, 2026-12-04, torch 2.15.0+cu132).
- The torch 2.15.0 wheel `arch_list` is sm_80, sm_90, sm_100, sm_110, sm_120. It has no sm_121 target (measured, 2026-12-05). The torch 2.7.1 and 2.8.0 wheels warn that 12.0 is their maximum capability, and still run.
- Existence of a compatible binary does not prove it is the fast one. Check the kernel name in a trace.

## Device limits (measured, 2026-12-05)

NVIDIA 580-series driver, CUDA driver API 13.0, toolkit 13.0, torch 2.15.0+cu132 (cuBLAS 13.4.1, cuDNN 9.26.0).

| Item | Value |
|---|---|
| SMs | 48 |
| Unified memory visible to CUDA | 121.7 GiB |
| L2 | 24 MiB |
| Threads per SM | 1536 |
| Registers per SM | 65,536 |
| Shared memory per block | 101,376 B |
| Integrated flag | `CU_DEVICE_ATTRIBUTE_INTEGRATED` (18) reads 1 |

`nvidia-smi` does not say whether the device shares host memory. Read `CU_DEVICE_ATTRIBUTE_INTEGRATED` through `libcuda.so.1` (ctypes works with no torch import), or `torch.cuda.get_device_properties(0).is_integrated`. Gate an integrated-only code path on that flag, not on CUDA being present or on host RAM size.

## Practical ceilings (measured)

Use these as the roof for a bound calculation, not the specification. Measured with no other GPU job, CUDA events, median of 5 to 30 runs.

| Test | Result | Kernel | Conditions |
|---|---:|---|---|
| Copy 4 GiB (read plus write) | 226 to 228 GB/s; 225.7 on 2026-12-07 | | 2026-12-04, 2026-12-05 and 2026-12-07, torch 2.15.0+cu132 |
| Read 4 GiB (fp32 sum) | 238 to 243 GB/s; 243.2 on 2026-12-07 | | same |
| bf16 GEMM 8192³ | 93 to 96 TFLOP/s | `nvjet_sm121_tst_mma_*` (cuBLAS, native SM121) | same |
| bf16 GEMM 4096 x 12288 x 3072 | 96 to 100 TFLOP/s | `nvjet_sm121_*` | same |
| bf16 GEMM sustained 32 to 45 s | 95 to 100 TFLOP/s, clock 2249 to 2346 MHz, 66 to 95 W, up to 71 °C, no throttle | `nvjet_sm121_*` | same |
| bf16 GEMM 8192³ sustained 60 s (the load health check in `diagnosis.md`) | 95.1 to 96.6 TFLOP/s per 5 s, clock 2151 to 2294 MHz, 89 to 95 W, 51 to 83 °C, utilization 96%, no throttle reason | `nvjet_sm121_*` | 2026-12-07, torch 2.15.0+cu132 |
| The `diagnosis.md` health-check snippet, 60 s | 93.6 to 94.8 TFLOP/s per 5 s, clock 2112 to 2236 MHz under load, 88 to 97 W, up to 85 °C, no throttle reason | `nvjet_sm121_*` | 2026-12-07, torch 2.15.0+cu132 |
| FP8 tensorwise `_scaled_mm`, operands already FP8, 8192³ | 198 to 210 TFLOP/s | | same |
| NVFP4 W4A4 kernel alone, 8192³ | about 300 TFLOP/s | `cutlass3x_sm120_bstensorop_..._ue4m3xe2m1` | 2026-12-04, torchao 0.18 |
| NVFP4 W4A4 linear with activation quantization, 8192³ | 161 to 163 TFLOP/s | same plus separate activation kernels | 2026-12-04 and 2026-12-05 |
| NVFP4 W4A4 linear with activation quantization, 4096 x 12288 x 3072 | 121 to 122 TFLOP/s | same | same |
| bf16 GEMM 16 x 4096 x 4096 (decode shape) | 3.6 TFLOP/s | `cutlass_80_wmma_tensorop_bf16_s161616gemm` | 2026-12-05 |
| NVFP4 W4A4 16 x 4096 x 4096 | 4.2 TFLOP/s | CUTLASS FP4 kernel | 2026-12-05 |

Read: memory reaches 83% (copy) to 89% (read) of the 273 GB/s specification. Dense bf16 is near 95 TFLOP/s. The idle clock is about 208 MHz and rises to about 2.25 to 2.5 GHz under load, so warm up before you time.

The driver moved to a newer 580-series release between the 2026-12-04 and 2026-12-05 rows. The figures agree across both.

## Externally reported peaks

Instruction and kernel-only figures from community work on SM121. They are not acceptance thresholds and not application speeds.

- About 511 TFLOP/s packed dense FP4 instruction throughput, 1,022 effective with sparsity, 256 for a byte-padded dense FP4 route (nvfp4bench).
- 356 TFLOP/s for one tuned NVFP4 CUTLASS GEMM (NVIDIA developer forum).

The NVFP4 linears measured above, activation quantization included, run 121 to 163 TFLOP/s.
