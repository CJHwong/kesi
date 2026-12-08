---
type: llm
focus: trace
weight: 1
---

The answer computes the batch-one decode floor as the weight bytes read per token divided by the measured bandwidth (about 16 GB / 228 to 243 GB/s, so roughly 14 to 15 tok/s at most), and concludes that about 13 tok/s is near the bandwidth roof, not a misconfiguration
