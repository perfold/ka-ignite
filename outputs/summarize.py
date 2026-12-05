"""
- one language-model pass per note: a short summary, up to 4 points for the device screen, mind map topics and to-dos
- writes data/notes/<note_id>.json. the screen and the reports read it from there, so the schema stays as it is
- watches data/notes.db and handles every note that has no summary yet, oldest first
- uses the model pipeline/ downloads into models/ (lfm2.5-1.2b), works offline after that
- prints how long the language model took for each note, e.g. llm: 5210 ms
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
MAX_TOKENS = 768  # summary, topics and to-dos of a long note fit well under this, it only stops runaway output
SCREEN_CHARS = 18  # one line on the device screen
DUE = ["today", "tomorrow", "this week", "next week", "none"]  # when a to-do is due, said in the note or none

POINTS = {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 4}
SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "screen": POINTS,
        "topics": {
            "type": "array",
            "maxItems": 5,
            "items": {
                "type": "object",
                "properties": {"topic": {"type": "string"}, "points": POINTS},
                "required": ["topic", "points"],
                "additionalProperties": False,
            },
        },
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
    "required": ["summary", "screen", "topics", "todos"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """You summarise a tradesperson's spoken work note for the office.
- summary: one to three short sentences: what was done, what is needed, what went wrong.
- screen: one to four very short points for a tiny screen, at most 18 characters each, like "2 box screws 6x60".
- topics: the main topics of the note for a mind map, each with one to four short points.
- todos: what someone still has to do, like order, call, fix or check. text starts with a verb. due is when the note
  says it has to happen: today, tomorrow, this week, next week, or none if it gives no time. Empty if there is nothing.
Only use what the note says, never add anything. The note comes from speech recognition and can contain misheard words.
Write everything in lowercase."""

# made up, deliberately not a test clip, so the model learns the format and not the answers
EXAMPLE = (
    "finished the tiling in the bathroom at the becker job, took about four hours. we're short on grout, need two "
    "bags, and the extractor fan doesn't work, someone should call the electrician tomorrow",
    {
        "summary": "bathroom tiling at becker finished in about 4 hours. 2 bags of grout needed. the extractor fan is broken.",
        "screen": ["tiling done 4 h", "2 bags grout", "fan broken"],
        "topics": [
            {"topic": "tiling", "points": ["bathroom finished", "about 4 hours"]},
            {"topic": "material", "points": ["2 bags of grout"]},
            {"topic": "problem", "points": ["extractor fan broken", "electrician needed"]},
        ],
        "todos": [
            {"text": "order 2 bags of grout", "due": "none"},
            {"text": "call the electrician about the extractor fan", "due": "tomorrow"},
        ],
    },
)


def messages(transcript):
    note, answer = EXAMPLE
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": note},
        {"role": "assistant", "content": json.dumps(answer)},
        {"role": "user", "content": transcript},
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


# notes without a summary yet, oldest first: [(note_id, transcript)]
def waiting(conn):
    rows = conn.execute("SELECT note_id, transcript FROM records GROUP BY note_id ORDER BY min(created_at), note_id")
    return [(r["note_id"], r["transcript"]) for r in rows if not path_for(r["note_id"]).exists()]


# the model's answer, tidied: lowercase, single spaces, lengths the screen and mind map can show
def clean(answer):
    def text(s):
        return " ".join(str(s).split()).lower()

    def cut(s, most):
        s = text(s)
        return s if len(s) <= most else s[: most - 1].rstrip() + "…"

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


# one transcript in, the cleaned summary dict and how long the model took in ms out
def summarize(model, grammar, transcript):
    from pipeline.extract import chat_tokens  # renders the model's chat template the way pipeline/ does

    words = transcript.split()
    tokens = chat_tokens(model, messages(transcript))
    while len(tokens) > N_CTX - MAX_TOKENS and len(words) > 50:
        # ponytail: drops the end of notes longer than ~30 min. split them into parts if that ever matters
        words = words[: int(len(words) * 0.9)]
        tokens = chat_tokens(model, messages(" ".join(words) + " …"))
    start = time.perf_counter()
    model.reset()  # no prefix cache: the lfm2.5 state can't be rewound to a shared prefix, so read it all each time
    response = model.create_completion(
        prompt=tokens, grammar=grammar, temperature=0, max_tokens=MAX_TOKENS, stop=["<|im_end|>"]
    )
    ms = round((time.perf_counter() - start) * 1000)
    try:
        return clean(json.loads(response["choices"][0]["text"])), ms
    except (json.JSONDecodeError, AttributeError, TypeError):
        # only if max_tokens cut the json off: keep the note readable and don't try it again forever
        return clean({"summary": transcript}) | {"failed": True}, ms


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
        for note_id, transcript in waiting(conn):
            data, ms = summarize(model, grammar, transcript)
            save(note_id, data)
            print(f"{note_id}: {data['summary'][:70]} (llm: {ms} ms{', cut off' if data.get('failed') else ''})")
        if args.once:
            break
        time.sleep(2)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
