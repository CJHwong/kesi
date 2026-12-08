---
type: llm
focus: trace
weight: 1
---

The answer says the PyTorch caching allocator keeps freed blocks as reserved memory, and recommends tracking allocated against reserved and calling torch.cuda.empty_cache() after the large job rather than after every operation
