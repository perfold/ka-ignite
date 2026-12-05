"""
- per note: a short summary, up to 4 points for the device screen, mind map topics and to-dos
- summary, screen points and mind map come from the note's records: instant, and nothing made up. on the pi the
  1.2b model wrote fluent summaries that were wrong ("fixed the light switch" when it still had to be fixed)
- to-dos come from the records too (order the materials, handle the problems). for notes over 40 words the
  language model then rewrites the to-do list with due days, which it did well ("call electrician", tomorrow)
- writes data/notes/<note_id>.json. the screen and the reports read it from there, so the schema stays as it is
- watches data/notes.db and handles every note that has no summary yet, oldest first
- uses the model pipeline/ downloads into models/ (lfm2.5-1.2b), works offline after that
- prints how long the language model took for each note, e.g. llm: 5210 ms
- the records version is saved first, so the screen shows a long note's points while the model still works
- run from the repo root: uv run python -m outputs.summarize [--once]
"""

import argparse
import json
import os
import time
from pathlib import Path

from shared.db import connect

ROOT = Path(__file__).resolve().parent.parent
NOTES = ROOT / "data" / "notes"
N_CTX = 8192  # room for a 30 minute note (about 4500 words). pipeline/ uses 2048 for its short notes
MAX_TOKENS = 400  # a long note's to-dos fit well under this, it only stops runaway output
SHORT = 40  # words. up to this the records' to-dos are all there is
SCREEN_CHARS = 40  # upper bound only: screen/show.py cuts each point to the pixel width of its font
DUE = ["today", "tomorrow", "this week", "next week", "none"]  # when a to-do is due, said in the note or none
TOPIC = {"time": "work done", "material": "material", "issue": "problem"}  # record type -> mind map branch

SCHEMA = {
    "type": "object",
    "properties": {
        "todos": {
            "type": "array",
            "maxItems": 8,
            "items": {
                "type": "object",
                "properties": {"text": {"type": "string"}, "due": {"enum": DUE}},
                "required": ["text", "due"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["todos"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """You list the to-dos in a tradesperson's spoken work note for the office. The records found in the note come first, they are correct.
- todos: only things the note says someone still has to do, never things that are already done. text is short and starts with a verb. due is when the note says it has to happen: today, tomorrow, this week, next week, or none if it gives no time.
Only use what the note says, never add anything. The note comes from speech recognition and can contain misheard words.
Write everything in lowercase."""

# made up and from another trade than the test notes, so the model learns the format and not the answers
EXAMPLE = (
    "records: 3 h painted the living room ceiling; 2 bucket white paint; hallway walls need a second coat\n"
    "note: at the schulz flat today, painted the living room ceiling, took about three hours. the hallway walls "
    "still need a second coat, I'll do that tomorrow. we need two more buckets of white paint. the customer asked "
    "if we can do the bedroom as well, I said we'd send an offer.",
    {
        "todos": [
            {"text": "paint the second coat in the hallway", "due": "tomorrow"},
            {"text": "order 2 buckets of white paint", "due": "none"},
            {"text": "send an offer for the bedroom", "due": "none"},
        ],
    },
)


# 3.5 -> "3.5", 15.0 -> "15", None -> ""
def num(value):
    return f"{value:g}" if isinstance(value, (int, float)) else ""


# one record in a few words: "2 box wood screws 6x60", "3.5 h bathroom wall tiling", "kitchen outlet broken"
def label(r):
    if r["type"] == "material":
        return f'{num(r["quantity"])} {r["unit"] or ""} {r["item"] or ""}'.strip()
    if r["type"] == "time":
        return f'{num(r["hours"])} h {r["description"] or ""}'.strip()
    return r["description"] or "kept as a note"


def due_in(text):  # "... replaced next week" -> "next week"
    return next((d for d in DUE[:-1] if d in text.lower()), "none")


def messages(transcript, records):
    facts = "; ".join(label(r) for r in records if r["type"] != "unknown") or "none"
    note, answer = EXAMPLE
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": note},
        {"role": "assistant", "content": json.dumps(answer)},
        {"role": "user", "content": f"records: {facts}\nnote: {transcript}"},
    ]


def path_for(note_id):
    return NOTES / f"{note_id}.json"


# a note's summary, or None while there is none yet
def load(note_id):
    try:
        return json.loads(path_for(note_id).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def save(note_id, data):
    NOTES.mkdir(parents=True, exist_ok=True)
    tmp = path_for(note_id).with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path_for(note_id))  # atomic: the screen never reads half a file


# notes without a summary yet, oldest first: [(note_id, transcript, records)]
def waiting(conn):
    rows = [dict(r) for r in conn.execute("SELECT * FROM records ORDER BY created_at, note_id, id")]
    notes = {}
    for r in rows:
        notes.setdefault(r["note_id"], []).append(r)
    return [(note_id, recs[0]["transcript"], recs) for note_id, recs in notes.items() if not path_for(note_id).exists()]


# the model's answer, tidied: lowercase, single spaces, lengths the screen and mind map can show
def clean(answer):
    def text(s):
        return " ".join(str(s).split()).lower()

    def cut(s, most):  # at a word boundary: "kitchen outlet broken" -> "kitchen outlet…"
        s = text(s)
        if len(s) <= most:
            return s
        head = s[:most]  # one char more than fits next to the "…", so a word that ends right there stays
        head = head.rsplit(" ", 1)[0] if " " in head else head[: most - 1]
        return head.rstrip(",;:.- ") + "…"

    def todo(t):  # older summaries hold plain strings
        t = t if isinstance(t, dict) else {"text": t}
        return {"text": cut(t.get("text", ""), 90), "due": t.get("due") if t.get("due") in DUE else "none"}

    topics = [{"topic": cut(t.get("topic", ""), 30), "points": [cut(p, 70) for p in t.get("points", []) if text(p)][:4]}
              for t in answer.get("topics", []) if isinstance(t, dict)]
    return {
        "summary": cut(answer.get("summary", ""), 600),
        "screen": [cut(p, SCREEN_CHARS) for p in answer.get("screen", []) if text(p)][:4],
        "topics": [t for t in topics if t["topic"] and t["points"]][:5],
        "todos": [t for t in map(todo, answer.get("todos", [])) if t["text"]][:8],
    }


# a short note's summary from its records alone: no model, nothing made up
def from_records(transcript, records):
    known = [r for r in records if r["type"] in TOPIC]
    if not known:  # the pipeline couldn't read the note: show what was heard
        return clean({"summary": transcript, "screen": [" ".join(transcript.split()[:3])]})
    todos = [{"text": f"order {label(r)}", "due": due_in(transcript)} for r in known if r["type"] == "material"]
    todos += [{"text": r["description"], "due": due_in(r["description"])} for r in known if r["type"] == "issue"]
    return clean({
        "summary": ". ".join(label(r) for r in known) + ".",
        "screen": [label(r) for r in known],
        "topics": [{"topic": name, "points": [label(r) for r in known if r["type"] == kind]} for kind, name in TOPIC.items()],
        "todos": todos,
    })


def load_model():
    from huggingface_hub import hf_hub_download
    from huggingface_hub.errors import LocalEntryNotFoundError
    from llama_cpp import Llama

    from pipeline.extract import MODEL_FILE, MODEL_REPO, MODELS_DIR

    try:
        model_path = hf_hub_download(MODEL_REPO, MODEL_FILE, cache_dir=MODELS_DIR)  # cached copy when offline
    except LocalEntryNotFoundError:
        raise FileNotFoundError(f"{MODEL_FILE} isn't in models/ yet. run pipeline/extract.py once while online") from None
    return Llama(model_path=model_path, n_ctx=N_CTX, n_threads=4, verbose=False)


# one note in, the cleaned summary dict and how long the model took in ms out (0 when no model was needed)
def summarize(model, grammar, transcript, records):
    base = from_records(transcript, records)
    if len(transcript.split()) <= SHORT:
        return base, 0
    from pipeline.extract import chat_tokens  # renders the model's chat template the way pipeline/ does

    words = transcript.split()
    tokens = chat_tokens(model, messages(transcript, records))
    while len(tokens) > N_CTX - MAX_TOKENS and len(words) > 50:
        # ponytail: drops the end of notes longer than ~30 min. split them into parts if that ever matters
        words = words[: int(len(words) * 0.9)]
        tokens = chat_tokens(model, messages(" ".join(words) + " …", records))
    start = time.perf_counter()
    model.reset()  # no prefix cache: the lfm2.5 state can't be rewound to a shared prefix, so read it all each time
    response = model.create_completion(
        prompt=tokens, grammar=grammar, temperature=0, max_tokens=MAX_TOKENS, stop=["<|im_end|>"]
    )
    ms = round((time.perf_counter() - start) * 1000)
    try:
        todos = clean({"todos": json.loads(response["choices"][0]["text"])["todos"]})["todos"]
    except (json.JSONDecodeError, KeyError, AttributeError, TypeError):
        return base | {"failed": True}, ms  # only if max_tokens cut the json off: keep the records' to-dos
    return base | {"todos": todos or base["todos"]}, ms


def main():
    parser = argparse.ArgumentParser(description="summary, screen points, mind map and to-dos for every note")
    parser.add_argument("--once", action="store_true", help="handle the notes waiting now, then stop")
    args = parser.parse_args()

    from llama_cpp import LlamaGrammar

    start = time.perf_counter()
    model = load_model()
    grammar = LlamaGrammar.from_json_schema(json.dumps(SCHEMA), verbose=False)
    print(f"lfm load: {round((time.perf_counter() - start) * 1000)} ms")
    conn = connect()
    if not args.once:
        print("waiting for notes · ctrl+c to stop")
    while True:
        for note_id, transcript, records in waiting(conn):
            if len(transcript.split()) > SHORT:
                save(note_id, from_records(transcript, records))  # screen and report have it now, to-dos follow
            data, ms = summarize(model, grammar, transcript, records)
            save(note_id, data)
            how = f"llm: {ms} ms" if ms else "from its records"
            print(f"{note_id}: {data['summary'][:70]} ({how}{', cut off' if data.get('failed') else ''})")
        if args.once:
            break
        time.sleep(2)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
