# Sources

Prefer official documentation for capabilities, the installed source and release notes for implementation support, and your own matched runs for performance decisions. Community results are leads.

| Topic | References |
|---|---|
| GB10 and DGX Spark | https://docs.nvidia.com/dgx/dgx-spark/hardware.html, https://docs.nvidia.com/dgx/dgx-spark/release-notes.html, https://docs.nvidia.com/dgx/dgx-spark/known-issues.html, https://docs.nvidia.com/dgx/dgx-spark/ |
| Architecture and compiler | https://developer.nvidia.com/cuda-gpus, https://docs.nvidia.com/cuda/blackwell-compatibility-guide/index.html, https://docs.nvidia.com/cuda/cuda-programming-guide/, https://docs.nvidia.com/cuda/parallel-thread-execution/, https://docs.nvidia.com/cuda/cuda-binary-utilities/index.html |
| Profiling | https://docs.nvidia.com/dgx/dgx-spark/nsight.html, https://docs.nvidia.com/nsight-systems/UserGuide/, https://docs.nvidia.com/nsight-compute/ProfilingGuide/, https://docs.pytorch.org/docs/stable/profiler.html, https://docs.nvidia.com/compute-sanitizer/ComputeSanitizer/index.html |
| GEMM and quantization | https://docs.nvidia.com/cuda/cublas/index.html, https://github.com/NVIDIA/cutlass, https://github.com/pytorch/ao, https://github.com/NVIDIA/Model-Optimizer, https://triton-lang.org/main/index.html |
| Attention and runtimes | https://docs.pytorch.org/docs/stable/generated/torch.nn.functional.scaled_dot_product_attention.html, https://docs.nvidia.com/deeplearning/cudnn/, https://github.com/Dao-AILab/flash-attention, https://docs.vllm.ai/, https://docs.sglang.ai/ |
| GB10 community leads | https://github.com/secYOUre/nvfp4bench, https://forums.developer.nvidia.com/t/sm121-cutlass-kernel-optimization-results-nvfp4-356-tflops-moe-grouped-gemm-on-dgx-spark/359960, https://forums.developer.nvidia.com/t/dgx-spark-sm121-software-support-is-severely-lacking-official-roadmap-needed/357663, https://forums.developer.nvidia.com/t/marlin-fix-nvfp4-actually-works-on-sm121-dgx-spark/365119 |
| GB10 power-delivery fault (externally reported) | https://forums.developer.nvidia.com/t/dgx-spark-performance-degradation-gpu-power-draw-issue/361294, https://www.xda-developers.com/why-your-dgx-spark-cluster-runs-at-half-speed-and-the-5-minute-fix/ |
| GB10 inference engine (externally reported evidence) | https://github.com/sharar-project/hibana/tree/5cbdb0b6b433553b48ac8d35e8568e29c6dfb8d5 |
| Media | https://developer.nvidia.com/video-codec-sdk, https://ffmpeg.org/documentation.html |
