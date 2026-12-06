"""
- the pipeline as a service: waits for voice notes and turns each one into pending records, no command per note
- loads speech-to-text and the language model once at startup, then watches data/inbox/ for new wav files
- the recorder (pipeline/record.py) records into data/inbox/recording/ and moves the wav up into data/inbox/ when
  done, so a half-written file is never read. files copied in by hand work too, once unchanged for a second
- per note: writes working to data/state, transcribes, runs the language model, saves the rows, moves the wav to
  data/audio/<note_id>.wav, then writes ready. the recorder writes recording, which working never overwrites
- the note's time comes from the file name if it's a timestamp (2026-12-05T10-42-13.wav), else from the file's time
- a note with no speech, or one that fails, goes to data/inbox/failed/ with the reason printed. the worker carries on
  and writes missed, so the screen can say it didn't catch that
- prints how long speech-to-text and the language model took for each note
- run from the repo root: uv run python -m pipeline.worker [--engine whisper]
- try it: cp data/clips/<file>.wav data/inbox/
"""

import argparse
import shutil
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from pipeline.extract import cache_prefix, extract, load_model
from pipeline.run import AUDIO_DIR, DATA_DIR, FIELDS, free_note_time, note_id_for, save_note
from pipeline.transcribe import ENGINES
from shared.db import connect

INBOX = DATA_DIR / "inbox"
FAILED = INBOX / "failed"
STATE = DATA_DIR / "state"  # one word for the screen: ready, recording, working or missed
POLL_S = 0.5  # how often the inbox is checked
SETTLE_S = 1.0  # a file that changed more recently than this may still be being written


# the state word, ready if there's no file yet
def read_state() -> str:
    try:
        return STATE.read_text().strip() or "ready"
    except FileNotFoundError:
        return "ready"


# temp file then rename, so the screen never reads a half-written word
def write_state(word: str) -> None:
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(word + "\n")
    tmp.replace(STATE)


# from a timestamp file name like the recorder's, else when the file was last written
def note_time(wav: Path) -> datetime:
    try:
        return datetime.strptime(wav.stem, "%Y-%m-%dT%H-%M-%S")
    except ValueError:
        return datetime.fromtimestamp(wav.stat().st_mtime)


# finished wav files in the inbox, oldest first
def waiting() -> list[Path]:
    now, found = time.time(), []
    for wav in INBOX.glob("*.wav"):  # not data/inbox/recording/, those are still being recorded
        try:
            changed = wav.stat().st_mtime
        except FileNotFoundError:  # moved away between listing and looking
            continue
        if now - changed >= SETTLE_S:
            found.append((changed, wav))
    return [wav for _changed, wav in sorted(found)]


# one note: speech-to-text, language model, pending rows, wav into data/audio/. false if no speech was heard
def handle(conn: sqlite3.Connection, asr, transcribe, model, prefix, wav: Path) -> bool:
    print(f"\n{wav.name}")
    transcript, asr_ms = transcribe(asr, wav)
    if not transcript.strip():
        shutil.move(wav, FAILED / wav.name)
        print(f"  no speech heard, moved it to data/inbox/failed/ (asr: {asr_ms} ms)")
        return False
    records, llm_ms = extract(model, prefix, transcript)
    when = free_note_time(conn, note_time(wav))
    audio = AUDIO_DIR / f"{note_id_for(when)}.wav"
    shutil.move(wav, audio)  # moved, not copied, so it's never handled twice
    try:
        saved = save_note(conn, when, transcript, audio.relative_to(DATA_DIR).as_posix(), records, asr_ms, llm_ms)
    except Exception:
        shutil.move(audio, FAILED / wav.name)  # no rows were saved, so the audio goes with the other failures
        raise
    print(f"  heard: {transcript}")
    print(f"  asr: {asr_ms} ms, llm: {llm_ms} ms")
    for row_id, record in saved:
        details = ", ".join(f"{field} {record[field]}" for field in FIELDS if record.get(field) is not None)
        print(f"  saved {row_id}: {record['type']}" + (f" ({details})" if details else ""))
    return True


def main():
    parser = argparse.ArgumentParser(description="waits for voice notes in data/inbox/ and saves pending records")
    parser.add_argument("--engine", choices=ENGINES, default="moonshine")  # same default as pipeline/run.py
    args = parser.parse_args()

    load_asr, transcribe = ENGINES[args.engine]
    start = time.perf_counter()
    asr = load_asr()
    print(f"{args.engine} load: {round((time.perf_counter() - start) * 1000)} ms")
    start = time.perf_counter()
    model = load_model()
    print(f"lfm load: {round((time.perf_counter() - start) * 1000)} ms")
    start = time.perf_counter()
    prefix = cache_prefix(model)
    print(f"prompt cache: {round((time.perf_counter() - start) * 1000)} ms")

    conn = connect()
    for folder in (INBOX, FAILED, AUDIO_DIR):
        folder.mkdir(parents=True, exist_ok=True)
    if read_state() in ("working", "missed"):
        write_state("ready")  # left over from a worker that stopped mid-note, or an old miss
    print("watching data/inbox/ for wav files. ctrl+c to stop")
    try:
        while True:
            wavs = waiting()
            for wav in wavs:
                if read_state() != "recording":
                    write_state("working")  # a new recording stays on screen, it matters more
                try:
                    saved = handle(conn, asr, transcribe, model, prefix, wav)
                except Exception as error:  # one bad note mustn't stop the device
                    if wav.exists():
                        shutil.move(wav, FAILED / wav.name)
                    print(f"  couldn't handle {wav.name}: {error}. moved it to data/inbox/failed/")
                    saved = False
                if not saved and read_state() != "recording":
                    write_state("missed")  # the screen says it didn't catch that, then times out by itself
            if wavs and read_state() == "working":
                write_state("ready")  # after the whole batch, so the screen doesn't flicker between notes
            time.sleep(POLL_S)
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        if read_state() == "working":
            write_state("ready")
        conn.close()


if __name__ == "__main__":
    main()
