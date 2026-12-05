"""
- turns a transcript into records (material, time, issue) with a small language model
- model: lfm2.5-1.2b-instruct from liquid ai, which liquid recommends for data extraction
- the model can only answer with json that fits our record shapes (a grammar built from a json schema)
- a note can start with an optional keyword (order, hours, problem) that fixes its record type
- reads the fixed part of the prompt (instructions and examples) once at startup and reuses it for every note
- prints the records and how long the language model took
- downloads the model into models/ on first run, works offline after that
- run from the repo root: uv run python -m pipeline.extract "need ten wall plugs" ["another note" ...]
"""

import argparse
import json
import re
import time
from functools import cache
from pathlib import Path

from huggingface_hub import hf_hub_download
from huggingface_hub.errors import LocalEntryNotFoundError
from jinja2.sandbox import ImmutableSandboxedEnvironment
from llama_cpp import Llama, LlamaGrammar, LlamaState

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "models"
MODEL_REPO = "LiquidAI/LFM2.5-1.2B-Instruct-GGUF"
# qad: liquid trained this 4-bit version to keep its accuracy. on the pi it matched Q4_K_M and was a bit faster
# its maths differs between arm and x86 (the laptop got 2 of 14 test notes wrong), so judge it on the pi
MODEL_FILE = "LFM2.5-1.2B-Instruct-QAD-Q4_0.gguf"  # 4-bit, ~700 mb. the 350m model was faster but made up extra records

# one shape per record type, each with only the fields that type uses (the rest stay null in the db)
MATERIAL = {
    "type": "object",
    "properties": {
        "type": {"const": "material"},
        "item": {"type": "string"},
        "quantity": {"type": "number"},
        "unit": {"type": "string"},
        "job": {"type": ["string", "null"]},
    },
    "required": ["type", "item", "quantity", "unit", "job"],
    "additionalProperties": False,
}
TIME = {
    "type": "object",
    "properties": {
        "type": {"const": "time"},
        "hours": {"type": "number"},
        "description": {"type": "string"},
        "job": {"type": ["string", "null"]},
    },
    "required": ["type", "hours", "description", "job"],
    "additionalProperties": False,
}
ISSUE = {
    "type": "object",
    "properties": {
        "type": {"const": "issue"},
        "description": {"type": "string"},
        "job": {"type": ["string", "null"]},
    },
    "required": ["type", "description", "job"],
    "additionalProperties": False,
}
# the whole answer is a list, since one note can give several records
SCHEMA = {
    "type": "object",
    "properties": {"records": {"type": "array", "items": {"anyOf": [MATERIAL, TIME, ISSUE]}}},
    "required": ["records"],
    "additionalProperties": False,
}

# optional first word of a note that fixes its record type, so the model doesn't have to guess it
# not final: check that moonshine hears each word reliably before telling workers to use them
KEYWORDS = {"order": "material", "hours": "time", "problem": "issue"}
SHAPES = {"material": MATERIAL, "time": TIME, "issue": ISSUE}

SYSTEM_PROMPT = """You turn a tradesperson's spoken work note into records.
Record types:
- material: something to order or that was used. item, quantity as a number, unit as a short singular word (box, pcs, m, roll, bag, tube). Use pcs for things counted one by one.
- time: work that was done. hours as a number and a short description of the task.
- issue: a problem or something to follow up. A short description.
job is the customer or site name if the note says one, otherwise null.
One note can give several records. Only record what the note says, never add things it doesn't mention.
The note comes from speech recognition and can contain misheard words. Read it the way a tradesperson most likely meant it.
Write sizes in short form (four by forty becomes 4x40) and descriptions in lowercase."""

# made-up notes, deliberately not the test clips, so the model learns the format and not the answers
# mostly one record per note: with too many two-record examples, small models invent a second record
# no empty-note example: it made the 1.2b model return nothing for real time and issue notes
EXAMPLES = [
    (
        "grab three rolls of insulating tape and a box of two hundred millimetre cable ties for the schmidt job",
        [
            {"type": "material", "item": "insulating tape", "quantity": 3, "unit": "roll", "job": "schmidt"},
            {"type": "material", "item": "200mm cable ties", "quantity": 1, "unit": "box", "job": "schmidt"},
        ],
    ),
    (
        "rewired the garage lights, about two hours",
        [{"type": "time", "hours": 2, "description": "rewired garage lights", "job": None}],
    ),
    (
        "boiler at the becker job is leaking at the pressure valve, someone needs to look at it tomorrow",
        [{"type": "issue", "description": "boiler leaking at pressure valve, check tomorrow", "job": "becker"}],
    ),
    (
        "need a bag of tile adhesive",
        [{"type": "material", "item": "tile adhesive", "quantity": 1, "unit": "bag", "job": None}],
    ),
    (
        "fitted the new sink in the utility room, took about an hour and a half. also we're out of silicone, need two tubes",
        [
            {"type": "time", "hours": 1.5, "description": "fitted new sink in utility room", "job": None},
            {"type": "material", "item": "silicone", "quantity": 2, "unit": "tube", "job": None},
        ],
    ),
]


# few-shot: the examples go in as earlier turns of the chat, so the model copies their format
def build_messages(transcript: str) -> list[dict]:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for note, records in EXAMPLES:
        messages.append({"role": "user", "content": note})
        messages.append({"role": "assistant", "content": json.dumps({"records": records})})
    messages.append({"role": "user", "content": transcript})
    return messages


# split off a leading keyword: "Order, two boxes of screws." -> ("material", "two boxes of screws.")
def split_keyword(transcript: str) -> tuple[str | None, str]:
    first, _, rest = transcript.strip().partition(" ")
    record_type = KEYWORDS.get(first.strip(",.:;!?").lower())  # speech-to-text adds capitals and punctuation
    if record_type is None or not rest.strip():
        return None, transcript  # no keyword, or nothing after it: the model decides the type
    return record_type, rest.strip()


# json schema for the answer: any record type, or only the one the keyword named
def schema_for(record_type: str | None) -> dict:
    if record_type is None:
        return SCHEMA
    records = {"type": "array", "items": SHAPES[record_type], "minItems": 1}
    if record_type != "material":
        records["maxItems"] = 1  # one time or issue entry per note, while an order can list several items
    return {"type": "object", "properties": {"records": records}, "required": ["records"], "additionalProperties": False}


# the grammar for each answer shape, built once and reused
@cache
def grammar_for(record_type: str | None) -> LlamaGrammar:
    return LlamaGrammar.from_json_schema(json.dumps(schema_for(record_type)), verbose=False)


# load the model once at startup, then reuse it for every note
def load_model() -> Llama:
    try:
        model_path = hf_hub_download(MODEL_REPO, MODEL_FILE, cache_dir=MODELS_DIR)  # falls back to the cached copy when offline
    except LocalEntryNotFoundError:
        raise FileNotFoundError(
            f"{MODEL_FILE} isn't in models/ yet and there's no internet to download it. run this once while online"
        ) from None
    return Llama(
        model_path=model_path,
        n_ctx=2048,  # room for the prompt with examples, the note and the answer
        n_threads=4,  # the pi 5 has 4 cores
        verbose=False,  # llama.cpp prints pages of load info otherwise
    )


# the chat as tokens, rendered with the model's own chat template
def chat_tokens(model: Llama, messages: list[dict]) -> list[int]:
    template = model.metadata["tokenizer.chat_template"]
    template = re.sub(r"{%-?\s*(end)?generation\s*-?%}", "", template)  # training-only marker that plain jinja doesn't know
    env = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True)
    env.globals["raise_exception"] = lambda message: (_ for _ in ()).throw(ValueError(message))  # some templates call it
    bos = model.detokenize([model.token_bos()], special=True).decode()
    eos = model.detokenize([model.token_eos()], special=True).decode()
    text = env.from_string(template).render(messages=messages, add_generation_prompt=True, bos_token=bos, eos_token=eos)
    return model.tokenize(text.encode(), add_bos=not text.startswith(bos), special=True)  # bos only if the template left it out


# read the part of the prompt that is the same for every note (instructions and examples) once,
# and keep the model's state after it. each note then only reads its own few tokens:
# on the pi this took a note from about 12 s to 4 s, with the same answers
def cache_prefix(model: Llama) -> LlamaState:
    a = chat_tokens(model, build_messages("alpha"))  # two prompts that differ only in the note,
    b = chat_tokens(model, build_messages("zulu"))  # so the tokens they share are the fixed part
    shared = 0
    while shared < min(len(a), len(b)) and a[shared] == b[shared]:
        shared += 1
    model.reset()
    model.eval(a[:shared])
    return model.save_state()


# one transcript in, a list of record dicts and how long it took in ms out
def extract(model: Llama, prefix: LlamaState, transcript: str) -> tuple[list[dict], int]:
    record_type, note = split_keyword(transcript)
    tokens = chat_tokens(model, build_messages(note))
    start = time.perf_counter()
    if tokens[: prefix.n_tokens] == list(prefix.input_ids[: prefix.n_tokens]):
        model.load_state(prefix)  # back to "instructions and examples read", so only the note's tokens get read
    else:
        model.reset()  # safety net: the note doesn't start with the cached tokens, so read everything (slow but right)
    response = model.create_completion(
        prompt=tokens,
        grammar=grammar_for(record_type),  # only schema-valid json can come out
        temperature=0,  # same note, same answer, so benchmarks are repeatable
        max_tokens=256,  # a few records are well under this, it only stops runaway output
        stop=["<|im_end|>"],  # end of the model's turn
    )
    ms = round((time.perf_counter() - start) * 1000)
    content = response["choices"][0]["text"]
    try:
        records = json.loads(content)["records"]
    except json.JSONDecodeError:
        records = []  # only if max_tokens cut the json off. the caller saves an unknown row instead
    return records, ms


def main():
    parser = argparse.ArgumentParser(description="turn transcripts into records")
    parser.add_argument("transcripts", nargs="+", help='one or more notes in quotes, e.g. "need ten wall plugs"')
    args = parser.parse_args()

    start = time.perf_counter()
    model = load_model()
    print(f"lfm load: {round((time.perf_counter() - start) * 1000)} ms")
    start = time.perf_counter()
    prefix = cache_prefix(model)
    print(f"prompt cache: {round((time.perf_counter() - start) * 1000)} ms ({prefix.n_tokens} tokens)")

    for transcript in args.transcripts:
        records, ms = extract(model, prefix, transcript)
        print(f"\n{transcript}")
        for record in records:
            print(f"  {json.dumps(record)}")
        if not records:
            print("  (no records)")
        print(f"llm: {ms} ms")


if __name__ == "__main__":
    main()
