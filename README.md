# Vedzora Local Video Studio — experimental Windows handoff

Local-only research prototype for Raj's Windows 11 / Dell Core Ultra 7 + 32GB RAM. **NOT production-ready. No autonomous publication or cloud fallback.** The goal is to benchmark the actual laptop, not claim overnight throughput before measuring it.

Based on design and workflow study of [MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo) at `bcd9bdb78fa761ffbdb95edc864330a5a577e914` (MIT, copyright 2024 Harry, MIT notice included). The standalone `vedzora_studio` extension does not require the original upstream web UI or its cloud/stock providers. Models keep their own licenses; no downloaded media, model binary, credentials, or third-party recordings are redistributed.

## Quick start (PowerShell, from repository root)

1. Have Python 3.12, Git, FFmpeg/FFprobe. Obtain the official Windows runtime builds below. Do not disable App Control or weaken security to launch them.
2. Run `python scripts/fetch_pinned_models.py --download --accept-model-licenses` for the pinned GGUF + Kokoro + Whisper files. Model download is explicit and checksum-verified, not automatic during inference. Roughly 5GB, plus local runtime/working space. Existing matching files are reused.
3. Install trusted Windows releases of [llama.cpp](https://github.com/ggml-org/llama.cpp), [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp), [RIFE ncnn Vulkan](https://github.com/nihui/rife-ncnn-vulkan), and [whisper.cpp](https://github.com/ggml-org/whisper.cpp); retain the exact RIFE v4.6 model files from the official distribution and verify their hashes from the manifest. If Intel Vulkan or CPU binaries are not available, hold, don't bypass.
4. Create a local Kokoro Python 3.12 environment at `runtime/kokoro/.venv` (or use another verified interpreter and set its exact path). Install the trusted dependencies needed by `tts_kokoro.py` (NumPy, ONNX Runtime, misaki with eSpeak). The cloud-tested wheel freeze is in docs; Windows-specific dependency availability is not yet verified.
5. Copy `vedzora-local-config.example.json` to `local-config.json`, update runtime paths and **independently verified Windows binary checksums**. Model hashes are already filled. The placeholder checksums intentionally fail preflight. Never use a hash from an untrusted binary as approval.
6. `python -m vedzora_studio preflight --config local-config.json`. Then `python -m unittest discover -s tests_local -v`. Use one small original topic first, e.g. edit the included example:
   `powershell -File .\vedzora-local-overnight.ps1 -Topics .\vedzora-topics.example.json -Config .\local-config.json -Out .\output -Hours 8 -PerVideoMinutes 20`
   The queue stops at time limits, preserves checkpoints and produces morning-report.json; no auto upload. No task scheduler registration or permanent OS power setting changes.

Optional original singing: the approved ACE-Step CPU route is separate from the automated video pipeline. See `docs/ACE-STEP-OPTIONAL.md`. Actual Hindi singing and scene quality must be checked manually.

## Actual evidence / limitations

35 scoped tests passed on cloud Linux; 4s real 24 FPS physical animation took approximately 231 seconds on available CPU. Visual art failed the desired polish, local image/planner/voice quality not consistently accepted, so this is a **test handoff, not a production release**. No Windows device benchmark, no 20–22 video/night claim. Benchmark the real laptop, report held jobs and inspect decoded video; don't count failed or merely rendered clips as usable. See [engineering report](docs/VEDZORA-LOCAL-STUDIO.md).
