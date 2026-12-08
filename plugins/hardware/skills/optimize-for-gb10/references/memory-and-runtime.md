# Unified memory, loading and residency on GB10

CPU and GPU share one physical pool (128 GB, 121.7 GiB visible to CUDA on the measured machine). Code written for a discrete card often moves memory around to make room. On GB10 most of those moves cost time and free nothing.

## Patterns to look for in upstream code

Read the upstream engine at its pinned revision, not only the local adapter.

| Pattern | Why it hurts on GB10 | Measured evidence |
|---|---|---|
| `.to("cpu")`, `.cpu()`, `offload`, `low_vram`, `device_map="auto"` with CPU offload, a `finally` that moves a model back to the CPU | Both sides are the same RAM. The move frees almost nothing and copies at page-fault speed. | A device-to-host copy into new pageable memory ran at about 160 MB/s (7.26 GB in 45.6 s). Removing a per-song generator offload in a 3B music model cut a warm song from 103.7 to 110.9 s down to 61.9 to 62.5 s, and the lowest `MemAvailable` moved only 0.4 GiB. Output samples identical. (2026-12-04, torch 2.15.0+cu132) |
| A decoder or helper moved back to the CPU after each use | Same as above. | Keeping a music model's audio decoder on the device after the first song: decode 3.5 s to 1.6 s on repeats, the process held about 1 GiB more, PCM identical. (2026-12-05) |
| `model.to(device)` on safetensors memory-mapped tensors | The device copy from mapped pages is slow, whether the file is in page cache or not. | mmap-backed tensors reached the device at 128 MB/s; the same tensors read into ordinary memory moved at 14 GiB/s. A video LoRA edit fell from 94.34 to 87.11 s warm and a staged upsampler move cut a warm job from 92.99 to 74.89 s. MP4s byte-identical. (2026-12-05, torch 2.15.0+cu132). With a verified cold cache: 0.14 GB/s cold and 0.14 to 0.17 GB/s warm. (2026-12-07, see the load table below) |
| A loader that reads safetensors with buffered `read()` calls, per tensor or the whole file, to avoid mmap | It avoids the slow device copy, but on a cold cache a buffered read is slower than a copy out of the map. | Cold: per-tensor `readinto` 0.98 to 1.19 GB/s and one whole-file `read()` 0.92 GB/s, against 4.8 GB/s for `.clone()` out of the map then `.to(device)`. (2026-12-07, see the load table below). The 2026-11 row "mmap 170 MB/s against a one-pass reader 1.2 GB/s" compared the device copy from mapped pages, not the disk read. |
| Model built in FP32, run under bf16 autocast | The kernels cast each weight to bf16 on every call anyway, so FP32 storage only doubles memory. | Holding the autocast Linear and Conv1d weights at bf16 cut a TTS child from 26,251 to 13,381 MiB resident and the idle machine footprint from 30.3 to 16.1 GiB. WAV and PCM hashes identical. (2026-12-05, torch 2.7.1+cu128) |
| Whole-model upcast to FP32 at load, then cast down | The load peak carries the FP32 copy. | Skipping the upcast for the autocast weights, upcasting only the other tensors, and cloning the mmap-backed bf16 weights into ordinary memory before the device move: cold peak 27.22 to 19.85 GiB, idle 16.8 to 14.6 GiB. Ten cases byte-identical. (2026-12-05, torch 2.7.1+cu128) |

Gate an integrated-only change on the integrated flag (see `hardware.md`). A discrete card keeps the upstream behaviour.

## Load a checkpoint onto the device

Measured 2026-12-07 on one DGX Spark: one 5.07 GB bf16 safetensors shard with 101 tensors, local NVMe, safetensors 0.8.0, torch 2.15.0+cu132. Each run in a fresh process, two runs per cell. Cold means the cache was verified empty with the method in `diagnosis.md`.

| Method | Cold GB/s | Warm GB/s | `MemAvailable` drop |
|---|---|---|---|
| `safe_open`, then `get_tensor(name).to("cuda")` (mmap-backed) | 0.14 | 0.14 to 0.17 | 9.4 to 10.6 GiB |
| `safe_open`, then `get_tensor(name).clone().to("cuda")` | 4.8 | 10.2 to 10.7 | 4.7 to 5.2 GiB |
| `safetensors.torch.load_file(path, device="cuda")` | 1.9 to 2.0 | 5.5 to 5.7 | 5.3 to 5.7 GiB |
| `readinto` each tensor's bytes into a host tensor, then `.to("cuda")` | 0.98 to 1.19 | 9.0 to 9.5 | 4.9 to 5.3 GiB, peak RSS 1.1 GiB |
| one `read()` of the whole file, parse, then `.to("cuda")` | 0.92 | 2.1 | 12.0 to 13.9 GiB |

- Copy out of the map first. `.clone()` then `.to(device)` was the fastest path both cold and warm.
- A direct `.to(device)` on a mapped tensor took 35 s for 5 GB, cold or warm. The mechanism is measured: the time is the same with the file fully in page cache, so the cost is the copy from mapped pages, not the disk.
- A buffered reader holds the least host memory (per tensor) but reads 4 to 5x slower cold than a faulted copy on this disk. Why the mapped copy reads faster cold is not measured. About 650 KB per major fault suggests large readahead; that is a hypothesis.
- A cold and a warm load differ by 2 to 10x. Say which one you measured.

## Release memory after a load

- Call `torch.cuda.empty_cache()` after a cast or a load that freed large blocks. Without it, in one measured pair, allocated fell from 21.44 to 14.46 GiB but reserved rose to 22.23 GiB.
- Call `malloc_trim(0)` (glibc, through ctypes) after a large host-side transient. One child idled 2.7 to 3.2 GiB lower trimmed than untrimmed, with the CUDA counters unchanged.
- Do not call `empty_cache()` after every operation by habit. Measure.

## Budgets for admission and residency

When a service keeps several models resident and admits requests against free memory:

- Read free memory from `MemAvailable`, not `mem_get_info` alone.
- Measure each model's peak as the `MemAvailable` drop from a baseline, cold (load included) and warm (peak above the idle model). A load spike and a warm transient do not overlap, so charge each alone.
- **A budget is not a credit.** The memory a resident model is declared to need (an upper bound, used to decide whether to keep it) differs from the memory you can count on getting back when you evict it (a measured lower bound). Example (measured 2026-12-05): a music model idled 7.2 GiB before its transcriber loaded and 10.3 GiB after. Its budget is 10.3, its credit 7.2. Use the budget to keep a model and the lower bound to credit or reclaim it. A build or checkpoint that was not measured gets no credit.
- Keep an OS reserve. Reject a configuration that fits only at idle.
- A component loaded lazily (for example a transcriber) raises the footprint for the life of the process. Declare the footprint with it.

## Kill and reclaim

- After SIGKILL, an engine process stays a zombie for 1.2 to 1.6 s while its memory unmaps. `MemAvailable` reaches its baseline only then (measured 2026-12-06, image and video model children).
- A parent that waits only for its launcher (for example a `uv run` wrapper) returns too early. In that gap a new request was refused: 49.2 GiB free against 63.5 plus 8 needed. After the fix, the same retry saw 118.6 to 119.2 GiB free.
- Wait for the whole process group to exit, with a bound. A status of "cancelled" can arrive before the memory returns (0.27 to 0.5 s against 1.2 to 1.8 s).

## Mixed models

- Re-run a model after an unrelated model has run, to catch allocator and residency effects.
- Moving to another model and back did not change outputs in the measured sequences (same SHA-256 before and after).
- Concurrent execution on one GPU does not add throughput by default; CPU work and GPU kernels compete for the same DRAM bandwidth. Measure it.

## Onboarding checklist for a model on GB10

1. Read the upstream engine at the pinned revision.
2. Search for device moves inside inference: `.cpu()`, `.to("cpu")`, offload hooks, `device_map`.
3. Ask whether each move reduces memory pressure on an integrated GPU. On GB10 it usually does not.
4. Measure the checkpoint load: mmap to device against ordinary memory to device.
5. List the components that persist across requests and those rebuilt per request.
6. Profile each stage: load, encode, infer, decode, postprocess, export.
7. Record peak allocated and reserved CUDA memory, and the lowest `MemAvailable`.
8. Time a cold request and at least two warm repeats with one seed and one shape.
9. Compare decoded samples or pixels, not only file hashes. A result envelope that carries a timestamp changes its hash every run.
10. Keep discrete-GPU behaviour. Gate an integrated-only change on the integrated flag.
11. Re-run the model after an unrelated model has run.

## Export and IPC

Measure before you touch them. In two video models the uint8 conversion and MP4 write took about 1.0 s after the pipeline returned (768 x 448 x 97 and 640 x 384 x 124), small against 30 to 250 s clips. One NVENC serves the whole machine.
