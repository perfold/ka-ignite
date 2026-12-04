"""
- turns a wav file into text with one of two engines:
  - whisper (faster-whisper, base.en model), the default
  - moonshine (small streaming model), built for small devices
- prints the text and how long speech-to-text took
- downloads the model into models/ on first run, works offline after that
- run from the repo root: uv run python -m pipeline.transcribe data/clips/<file>.wav [--engine moonshine]
"""

import argparse
import sys
import time
from pathlib import Path

from faster_whisper import WhisperModel
from moonshine_voice import ModelArch, Transcriber, get_model_for_language, load_wav_file

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "models"
WHISPER_MODEL = "base.en"  # english-only, faster and more accurate than the multilingual base
MOONSHINE_ARCH = ModelArch.SMALL_STREAMING  # 123m params, nearest size to whisper base.en (74m), supports keyterms


# load whisper once at startup, then reuse it for every note
def load_whisper() -> WhisperModel:
    return WhisperModel(
        WHISPER_MODEL,
        device="cpu",  # the pi has no gpu
        compute_type="int8",  # 8-bit weights: smaller and faster on cpu, small accuracy cost
        download_root=str(MODELS_DIR),
    )


# speech to text for one wav file, returns the text and how long it took in ms
def transcribe_whisper(model: WhisperModel, wav_path: Path) -> tuple[str, int]:
    start = time.perf_counter()
    segments, _info = model.transcribe(str(wav_path), language="en")  # fixed language, no detection
    text = " ".join(segment.text.strip() for segment in segments)  # segments is lazy, decoding happens here
    ms = round((time.perf_counter() - start) * 1000)
    return text, ms


# load moonshine once at startup, then reuse it for every note
def load_moonshine() -> Transcriber:
    model_path, arch = get_model_for_language("en", MOONSHINE_ARCH, cache_root=MODELS_DIR / "moonshine")
    return Transcriber(model_path=model_path, model_arch=arch)


# same as transcribe_whisper, but with moonshine
def transcribe_moonshine(transcriber: Transcriber, wav_path: Path) -> tuple[str, int]:
    start = time.perf_counter()  # file loading counts too, whisper's timing includes it as well
    audio, sample_rate = load_wav_file(wav_path)
    transcript = transcriber.transcribe_without_streaming(audio, sample_rate)
    text = " ".join(line.text.strip() for line in transcript.lines)  # one line per spoken phrase
    ms = round((time.perf_counter() - start) * 1000)
    return text, ms


# engine name -> (load function, transcribe function)
ENGINES = {
    "whisper": (load_whisper, transcribe_whisper),
    "moonshine": (load_moonshine, transcribe_moonshine),
}


def main():
    parser = argparse.ArgumentParser(description="speech to text for one wav file")
    parser.add_argument("wav", type=Path, help="path to a wav file, e.g. data/clips/<file>.wav")
    parser.add_argument("--engine", choices=ENGINES, default="whisper")
    args = parser.parse_args()
    if not args.wav.exists():
        sys.exit(f"no file at {args.wav}. check the path, test clips live in data/clips/")
    load, transcribe = ENGINES[args.engine]

    start = time.perf_counter()
    model = load()
    print(f"{args.engine} load: {round((time.perf_counter() - start) * 1000)} ms")

    text, ms = transcribe(model, args.wav)
    print(text)
    print(f"asr: {ms} ms")


if __name__ == "__main__":
    main()
