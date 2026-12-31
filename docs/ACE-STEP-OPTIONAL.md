# Optional original song generation (separate local workflow)
The tested CPU source was ACE-Music/acestep.cpp commit ed53caf164e4492a5620b2e3f2264629cf66da24 with GGML f3bc6505c4e2ede83a193e0fb4695938ff3804fd. Build from the official source for your actual Windows CPU; do not import the Linux runtime or bypass App Control. The original music pipeline does not automatically invoke ACE-Step in the overnight prototype; generated audio may be supplied separately and must pass lyric/quality review.
Verify these local original music model files before any inference (licenses from model creator and source apply):
- Serveurperso/ACE-Step-1.5-GGUF `acestep-v15-turbo-Q4_K_M.gguf` 1445710272B SHA256 55b4d8514850f3d0f82536f37e99673aaf48df802b5ae5b153eea32a2e2daa5e
- `Qwen3-Embedding-0.6B-Q8_0.gguf` 784144960B SHA256 972f23255e46adfe744a0eb9a0039f3c63988f65753b0968d776e8b27168c321
- `vae-BF16.gguf` 337420928B SHA256 0599862ac5d15cd308e1d2e368373aea6c02e25ebd1737ad4a4562a0901b0ef8
Use https://huggingface.co/Serveurperso/ACE-Step-1.5-GGUF and check these exact hashes. Never recreate protected songs/melodies or use outside recordings. Windows runtime not verified.
