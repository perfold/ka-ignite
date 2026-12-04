"""
- turns a wav file into text with whisper (faster-whisper, base.en model)
- prints the text and how long speech-to-text took
- downloads the model into models/ on first run, works offline after that
- run from the repo root: uv run python -m pipeline.transcribe data/clips/<file>.wav
"""

import sys
import time
from pathlib import Path

from faster_whisper import WhisperModel

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "models"
WHISPER_MODEL = "base.en"  # english-only, faster and more accurate than the multilingual base


# load whisper once at startup, then reuse it for every note
def load_whisper() -> WhisperModel:
    return WhisperModel(
        WHISPER_MODEL,
        device="cpu",  # the pi has no gpu
        compute_type="int8",  # 8-bit weights: smaller and faster on cpu, small accuracy cost
        download_root=str(MODELS_DIR),
    )


# speech to text for one wav file, returns the text and how long it took in ms
def transcribe(model: WhisperModel, wav_path: Path) -> tuple[str, int]:
    start = time.perf_counter()
    segments, _info = model.transcribe(str(wav_path), language="en")  # fixed language, no detection
    text = " ".join(segment.text.strip() for segment in segments)  # segments is lazy, decoding happens here
    ms = round((time.perf_counter() - start) * 1000)
    return text, ms


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: uv run python -m pipeline.transcribe <path/to/clip.wav>")
    wav_path = Path(sys.argv[1])
    if not wav_path.exists():
        sys.exit(f"no file at {wav_path}. check the path, test clips live in data/clips/")

    start = time.perf_counter()
    model = load_whisper()
    print(f"whisper load: {round((time.perf_counter() - start) * 1000)} ms")

    text, ms = transcribe(model, wav_path)
    print(text)
    print(f"asr: {ms} ms")


if __name__ == "__main__":
    main()
