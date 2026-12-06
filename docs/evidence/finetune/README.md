# Fine-tuning run provenance

`settings.json` records the repository revision checked out by the Colab setup (`repo_commit`: `8cd2e9b505e1a96f9cee4eb3ba83f35f623dd929`). During that run, notebook cells were patched in the Colab session with the fixes later merged in these pull requests:

- [PR #50](https://github.com/includeduck/IdeaGen/pull/50): use the supported fractional warmup setting and restore LoRA adapter parameters to FP32 after `SFTTrainer` initialization.
- [PR #51](https://github.com/includeduck/IdeaGen/pull/51): make GGUF conversion work with Colab's Python 3.13 and preserve/check Qwen's tokenizer, RoPE base, end token, and chat template.
- [PR #52](https://github.com/includeduck/IdeaGen/pull/52): add `schemas/src` explicitly to the smoke-check import path.

The evidence files describe the completed run using those in-session fixes. The GGUF weights are intentionally excluded from this repository and are shared privately.
