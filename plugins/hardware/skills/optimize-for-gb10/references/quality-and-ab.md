# Fair A/B tests and the quality gate

## Classify the change before you test it

| Class | Examples | Gate |
|---|---|---|
| A: same model, same arithmetic intent | Repack with the same values and scales, shape-aware dispatch, fusion, a kernel or library swap, graph replay, removing a sync or a copy, caching an immutable input | Parity with a reference within a tolerance set before the run, then an output check on real workloads |
| B: same model, approximate arithmetic | A new weight or activation precision, mixed precision, a compressed KV cache or state | Opt-in. Compare with the current checkpoint and with the class A baseline. Use the three-level gate. Never call it lossless. |
| C: changes the model's behaviour | Fewer steps, a new schedule, dropped experts, relaxed speculative acceptance, distillation, retraining | Not an optimization. Write a separate proposal with the quality trade-off. |

**Class A is not always bit-identical.** A kernel or library swap can change the summation order. A few-step diffusion model or a long autoregressive generation can turn that rounding into a visibly different output. Two measured cases on GB10:

- A cuBLAS upgrade in an audio model: 37 to 40% faster, but a 22 s generation correlated only 0.84 with the old output.
- A forced cuDNN attention backend in a 6-step image model: no end-to-end speed gain, and generates changed composition (PSNR 11 to 33 dB).

If the output changes beyond rounding on a real workload, the change is a quality decision for the owner. Give them a blind comparison (randomized sides, no build labels, a separate answer key), not a speedup figure.

## Fair A/B

1. Fix the model revision, input, seed, shape, steps and sampler. Change one variable per run.
2. Warm up until stable. Alternate A and B. Record the GPU clock and temperature with each run.
3. Report medians and spread over repeated runs, not one best run. A first guide: 30 or more short steady-state requests where practical, 5 to 10 for expensive clips. Do not infer tail latency from a handful of samples.
4. Check quality on more than one seed. The same seed does not give the same output across backends.
5. Time the path the product takes. A scratch script that skips the product's wrapper, compile, patches or residency measures something else.
6. Count the realized output: tokens, frames, audio seconds. A shorter song or answer is not a faster implementation. Report time per committed result.
7. Set the acceptance criteria before the run: the gain that beats run-to-run noise, the memory budget and the quality margin.
8. Record losing results too.
9. Run one GPU job at a time. Discard any timing that ran next to another GPU job.
10. Take a digest of the code and weights under test at the moment of measurement. A digest taken later says nothing about the bytes that ran.

## Noise floor first

Before you call an output difference real, measure the baseline against itself:

- Same seed, cold against warm, same build. In one image model this gave 0 differing pixels, so any difference between builds came from the build.
- Same build across a shape or batch change.
- Compare decoded pixels or samples, not result files. A file that embeds a timestamp hashes differently every run.

## Three-level quality gate

1. **Operator.** Compare with a reference on the real shapes, with padding and edge cases. Report max and mean absolute difference, NaN or Inf, and cosine or a norm. Use bit equality only where a change promises it.
2. **Pipeline.** Per-stage statistics, realized output length, cancellation, request isolation, memory peaks.
3. **Task.** A paired comparison over several seeds and prompts, blind when quality can change. Set the acceptable margin first. A difference that is not significant does not prove equivalence. Do not pass a candidate on one aggregate score while a material workload regresses.

Useful output metrics by modality (from the measured cases):

- Image: mean absolute difference per pixel, PSNR, a blind side-by-side review.
- Audio: waveform correlation, SNR, log-mel L1, same duration and level, a blind listening pair.
- Video: per-frame PSNR or SSIM, temporal consistency, a blind review.
- LLM: logit KL against a self-comparison floor, task accuracy, output length.

## Acceptance checklist

- The gain beats run-to-run spread on the product path.
- Memory fits the budget at the peak, not only at idle.
- Output is identical, or within a tolerance set before the run, or the owner accepted the difference after a blind comparison.
- Cancellation, error paths and other models still work.
- The change is gated to GB10 (integrated flag, wheel version) when it would hurt elsewhere.
- The record is written, with a retest condition.
