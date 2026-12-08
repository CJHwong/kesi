# Diagnosis on GB10

## Order

1. **Health.** Clocks, temperature, power, throttle reasons, other GPU jobs, memory pressure. A slow run on an unhealthy machine says nothing about the code.
2. **End to end.** Time the real request on the product path. Separate cold process, model load (cold disk against warm page cache), first compile or graph capture, and warm resident runs.
3. **Stages.** Load, encode, prefill, denoise or decode, VAE or codec, export, IPC. Find the stage that takes most of the time.
4. **Kernels.** Only in the dominant stage. Nsight Systems for the timeline, a few kernels at most for deeper work.
5. **Amdahl.** A 2x faster kernel in a 10% stage saves 5%. Stop when the ceiling of a change is below run-to-run noise.

## Capture the environment

Run this in the interpreter that serves the model, not the parent environment. A worker that pins its own torch also pins the cuBLAS, cuDNN and CUPTI inside that wheel.

```python
import platform, torch
print(platform.machine(), torch.__version__, torch.version.cuda)
print("cuDNN", torch.backends.cudnn.version())
print(torch.cuda.get_device_capability(0), torch.cuda.get_arch_list())
props = torch.cuda.get_device_properties(0)
print(props, getattr(props, "is_integrated", "unknown"))
print(torch.cuda.mem_get_info())
```

```sh
nvidia-smi -q | head -60
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv
nvidia-smi --query-gpu=timestamp,utilization.gpu,clocks.sm,temperature.gpu,power.draw,clocks_event_reasons.active --format=csv -l 1
grep -E 'MemTotal|MemAvailable' /proc/meminfo
nvcc --version; nsys --version; ncu --version
```

`nvidia-smi`'s CUDA version is the driver's supported level, not the toolkit or the runtime in the wheel. Check which fields `nvidia-smi --help-query-gpu` supports on the installed driver. An unsupported field is not a failure; record it as unavailable.

## Load health check

Idle readings say little: the clock idles near 208 MHz. Read the GPU under a known load before you time anything, and again when a run is slower than its record.

1. Confirm that no other GPU job runs (see the safety rules in `SKILL.md`).
2. Run a sustained bf16 GEMM for 60 s and sample the GPU once a second:

```sh
nvidia-smi --query-gpu=timestamp,clocks.sm,power.draw,utilization.gpu,clocks_event_reasons.active,temperature.gpu --format=csv -l 1 > health.csv &
SAMPLER=$!
python - <<'PY'
import time, torch
a = torch.randn(8192, 8192, device="cuda", dtype=torch.bfloat16)
b = torch.randn(8192, 8192, device="cuda", dtype=torch.bfloat16)
for _ in range(5): a @ b
torch.cuda.synchronize()
end = time.time() + 60
while time.time() < end:
    start, n = time.time(), 0
    while time.time() - start < 5:
        a @ b; n += 1
        if n % 20 == 0:
            torch.cuda.synchronize()  # keep the queue short, so each line covers about 5 s
    torch.cuda.synchronize()
    print(f"{2 * 8192**3 * n / (time.time() - start) / 1e12:.1f} TFLOP/s")
PY
kill $SAMPLER
```

3. Compare with the healthy band, measured on one DGX Spark (2026-12-04 to 2026-12-07, torch 2.15.0+cu132): 93 to 100 TFLOP/s (this snippet read 93.6 to 94.8 on 2026-12-07), SM clock 2112 to 2346 MHz (2249 to 2346 on 2026-12-04 and 2026-12-05, 2112 to 2307 on 2026-12-07), 66 to 97 W, no throttle reason (`0x0`), up to 85 °C after 60 s.

| Reading | Meaning |
|---|---|
| Inside the band | The GPU is healthy. A slow run is the code or the stack. |
| A throttle reason is set (thermal, power cap) | Cooling or power. Read the reason bits, check airflow, and tell the owner. |
| Clock near 600 MHz, utilization near 100%, power near 14 W, no throttle reason | The power-delivery fault below. |

**The power-delivery fault (externally reported).** Owners report a GB10 that runs at about 591 to 611 MHz with about 98% utilization and about 14 W, with no throttle reason, so every job takes 1.8 to 2x longer. A reboot does not clear it. A cold power cycle does: shut down, remove the power cable, wait, and start again. Sources: the XDA article "Why your DGX Spark cluster runs at half speed" (https://www.xda-developers.com/why-your-dgx-spark-cluster-runs-at-half-speed-and-the-5-minute-fix/) and an NVIDIA developer forum thread on DGX Spark performance degradation and GPU power draw (`sources.md`). Not reproduced on the records machine, which read healthy on 2026-12-07.

If you see the fault, stop the measurement and tell the machine's owner. The cold power cycle is the owner's action, not yours: do not change clocks, power limits or firmware.

## Measure memory correctly (measured, 2026-12-04 to 2026-12-06)

1. `nvidia-smi` shows total memory use as `N/A`. This is expected: there is no dedicated GPU memory. Per-process GPU memory is still listed.
2. `cudaMemGetInfo` and `torch.cuda.mem_get_info` ignore memory the kernel could reclaim. They can read lower than what you can allocate. Read `MemAvailable` in `/proc/meminfo` as well.
3. For a peak, sample `MemAvailable` (for example five times a second) from before the submit to the end, and report the drop from a baseline. Say whether the baseline had the model resident.
4. Page cache holds model files after a load. It is reclaimable, but a cold load and a warm load differ: one 17.9 GB load took 42 s from disk and 29 s from page cache. Say which one you measured. To measure a cold load without root, see "Measure a cold load on a shared machine".
5. Do not add RSS, CUDA allocated and `MemAvailable` together. They overlap.
6. Track allocated against reserved. The allocator keeps freed blocks; a cast or a load can leave reserved memory high until `torch.cuda.empty_cache()`.
7. glibc keeps freed host pages in its arena. After a large host-side transient, `malloc_trim(0)` returned 2.7 to 3.2 GiB in one measured child while the CUDA counters did not move.

## Measure a cold load on a shared machine

Warnings first:

- `posix_fadvise(POSIX_FADV_DONTNEED)` evicts the file's pages for every process on the machine, not only yours. Evict only a file you own, or a private copy of it. Never evict a weight file another project may load next.
- Do not drop the page cache machine-wide (`/proc/sys/vm/drop_caches`). It needs root, and it makes every other user's next load cold.
- DONTNEED does not evict a page another process has mapped. If the file stays resident after the evict, stop and report. Do not retry in a loop.

Procedure (measured to work without sudo on a DGX Spark, 2026-12-07):

1. Open the file read-only and call `os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)`.
2. Verify with `mincore`: map the file, call libc `mincore` through `ctypes`, and count resident pages. Accept the run as cold only at 0% resident (the measured runs read 0.0%). Treat a warm run as warm only at 100%.
3. Load in a fresh process. A process that already touched the file is not cold.
4. Corroborate with the disk read counters: the device's sectors read in `/proc/diskstats` or `/sys/block/<dev>/stat`, before and after. On a cold run they rose by the file size; on a warm run by 0. These counters are machine-wide, so another job's reads add to them. They support a cold read; they do not prove it.
5. Report the file size, the cold and warm figures, the resident fraction before and after, and the method.


| Tool | State | Use |
|---|---|---|
| Nsight Systems 2025.3.2 | Works | Timeline, kernel names and shares, CPU gaps, launch counts. The first pass. |
| Nsight Compute 2025.3.1 | Names the chip GB20B. A user without counter permission gets `ERR_NVGPUCTRPERM`. | Check `ncu --query-metrics` before you plan on SM, memory, occupancy or stall metrics. Do not change the permission yourself. |
| `torch.profiler` with torch 2.7.1+cu128 | CUPTI reports `CUPTI_ERROR_INVALID_DEVICE`; no CUDA kernels are recorded (2026-12-06). | Use `nsys` with `torch.autograd.profiler.emit_nvtx()` in that environment. |
| `torch.profiler` with torch 2.15.0+cu132 | Records CUDA kernels (2026-12-07). Check that a trace has CUDA kernels before you rely on it on another stack. | `record_shapes=True` finds the layer behind an odd kernel. |

Example captures. Replace the workload and the filter.

```sh
nsys profile --trace=cuda,nvtx,osrt --sample=none -o trace python workload.py
nsys stats --report cuda_gpu_kern_sum trace.nsys-rep
# only if counters are readable:
ncu --set basic --kernel-name 'regex:HOT_KERNEL' --launch-count 3 -o hot python workload.py
```

To attribute kernels to aten ops, wrap the run in `torch.autograd.profiler.emit_nvtx()` and export the trace to SQLite (`nsys export --type sqlite`). Without aten NVTX, a generic `elementwise_kernel` cannot be tied to a layer; grid size and its neighbours in the timeline are the next clue.

Trace the process that does the GPU work. With a parent that spawns a child, confirm the child pid is in the capture.

Keep profiler runs apart from timing runs. A profiler changes timing.

## Classify the bottleneck

| Evidence | Look at |
|---|---|
| GPU busy, GEMM share high, kernel near 95 TFLOP/s bf16 | The GEMM is at its roof. Only fewer bytes or lower precision with native compute helps. |
| GEMM well below its roof at a wide shape | The kernel name. An `sm80` CUTLASS or WMMA kernel, a `magma_sgemmEx` SIMT kernel, or a bias epilogue can explain it. |
| Small-M GEMM (decode) | Compare time with weight bytes / measured bandwidth. If equal, it is at the roof. |
| Many short kernels, CPU gaps | Launch bound. CUDA graphs, static cache, fewer syncs (`.item()`, `.cpu()`, pageable copies). |
| Large attention share | The SDPA backend, mask, head dimension, sequence length. Compare backends at the real shape. |
| Large elementwise share | Name the op: activation quantization (abs, amax, cast), strided RoPE, concatenations. |
| Slow load | mmap reads to the device, an FP32 upcast, conversion per load. See `memory-and-runtime.md`. |
| Slow over time | Clock, temperature, memory pressure, another job. |

## Bound calculations

- Dense GEMM work is 2MNK FLOPs. Arithmetic intensity is FLOPs per byte moved.
- Small-M example (measured, 2026-12-05, torch 2.15.0+cu132): 16 x 4096 x 4096 bf16 reads a 32 MiB weight, so 16 FLOP/byte at 228 GB/s gives 3.6 TFLOP/s. Measured 3.6. The kernel is not the fault.
- For a decode step, sum the weight and KV bytes read per token and divide by about 228 to 243 GB/s. That is the floor for one step without batching.
