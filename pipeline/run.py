"""
- voice notes in, pending records out: wav -> speech-to-text -> language model -> rows in data/notes.db
- loads both models once at startup, then handles every wav given on the command line
- copies each wav to data/audio/ and writes one row per record, all sharing the note's id
- if the language model finds nothing usable, writes one unknown row with the transcript, so no note is lost
- prints how long speech-to-text and the language model took for each note
- run from the repo root: uv run python -m pipeline.run data/clips/<file>.wav [more.wav ...] [--engine whisper]
"""

import argparse
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from pipeline.extract import cache_prefix, extract, load_model
from pipeline.transcribe import ENGINES
from shared.db import connect

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
AUDIO_DIR = DATA_DIR / "audio"
FIELDS = ("job", "item", "quantity", "unit", "hours", "description")  # record fields the language model fills


# note ids are the local time in a form that's safe in file names, e.g. 2026-12-05T10-42-13
def note_id_for(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H-%M-%S")


# the note's time, moved on a second if another note already has it (e.g. several files in the same second)
def free_note_time(conn: sqlite3.Connection, when: datetime) -> datetime:
    while conn.execute("SELECT 1 FROM records WHERE note_id = ?", (note_id_for(when),)).fetchone():
        when += timedelta(seconds=1)
    return when


# write a note's records as pending rows, or one unknown row if the model found nothing
def save_note(
    conn: sqlite3.Connection, when: datetime, transcript: str, audio: str, records: list[dict], asr_ms: int, llm_ms: int
) -> list[tuple[str, dict]]:
    note_id = note_id_for(when)
    rows = records or [{"type": "unknown"}]  # keeps the transcript, so the note isn't lost
    saved = []
    with conn:  # commits at the end, without it sqlite silently drops the writes
        for number, record in enumerate(rows, start=1):
            row_id = f"{note_id}-{number}"
            conn.execute(
                """INSERT INTO records (id, note_id, job, type, item, quantity, unit, hours, description,
                                        transcript, audio, asr_ms, llm_ms, created_at)
                   VALUES (:id, :note_id, :job, :type, :item, :quantity, :unit, :hours, :description,
                           :transcript, :audio, :asr_ms, :llm_ms, :created_at)""",
                {
                    "id": row_id,
                    "note_id": note_id,
                    "type": record["type"],
                    **{field: record.get(field) for field in FIELDS},  # fields this type doesn't use stay null
                    "transcript": transcript,
                    "audio": audio,
                    "asr_ms": asr_ms,
                    "llm_ms": llm_ms,
                    "created_at": when.isoformat(timespec="seconds"),
                },
            )
            saved.append((row_id, record))
    return saved


def main():
    parser = argparse.ArgumentParser(description="voice notes in, pending records out")
    parser.add_argument("wavs", nargs="+", type=Path, help="one or more wav files, e.g. data/clips/<file>.wav")
    parser.add_argument("--engine", choices=ENGINES, default="moonshine")  # faster than whisper on the pi, and got more clips right
    args = parser.parse_args()
    missing = [str(wav) for wav in args.wavs if not wav.exists()]
    if missing:  # checked before the slow model loading
        sys.exit(f"no file at {', '.join(missing)}. check the path, test clips live in data/clips/")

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
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    for wav in args.wavs:
        when = datetime.now()  # roughly when the note was recorded, once audio comes live from the device
        print(f"\n{wav}")
        transcript, asr_ms = transcribe(asr, wav)
        if not transcript.strip():
            print(f"  no speech heard, nothing saved (asr: {asr_ms} ms)")
            continue
        records, llm_ms = extract(model, prefix, transcript)
        when = free_note_time(conn, when)
        audio = AUDIO_DIR / f"{note_id_for(when)}.wav"
        shutil.copy2(wav, audio)
        saved = save_note(conn, when, transcript, audio.relative_to(DATA_DIR).as_posix(), records, asr_ms, llm_ms)
        print(f"  heard: {transcript}")
        print(f"  asr: {asr_ms} ms, llm: {llm_ms} ms")
        for row_id, record in saved:
            details = ", ".join(f"{field} {record[field]}" for field in FIELDS if record.get(field) is not None)
            print(f"  saved {row_id}: {record['type']}" + (f" ({details})" if details else ""))
    conn.close()


if __name__ == "__main__":
    main()
