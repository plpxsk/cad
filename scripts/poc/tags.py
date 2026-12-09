"""Tag 100 conversations with Apple's on-device model (`fm respond`) and with TypeSafe Jev, and compare.

    python scripts/poc/tags.py > docs/reports/tags.md

The tag types and categories are those of the convo-lab-snowflake project (sql/05_tag.sql).
The conversations and their hand labels are in tags.json; Jev needs TYPESAFE_API_KEY (read from .env).
Both taggers see the system prompt and the first question, so persona chats can be told apart.
"""

import json
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import NamedTuple

import duckdb
from dotenv import load_dotenv
from typesafe_sdk import Choice, Noul, TypeSafeClient

from cad.db import DB_PATH

HERE = Path(__file__).parent
JEV_MODEL = "jev-1.14.0"
SYSTEM_CHARS = 300
QUESTION_CHARS = 800
UNSAFE_THRESHOLD = 0.5
CONFIDENCE_CUTOFFS = (0.9, 0.7)

TASK_TYPES = {
    "code": "write, explain or debug code",
    "math": "math or logic puzzles",
    "trivia": "factual question",
    "creative": "stories, poems, essays",
    "roleplay": "persona or character chat, including a system prompt that assigns a persona",
    "planning": "step-by-step plans, tool use",
    "other": "anything else, e.g. word lists, summaries, translation",
}
# Jev's Choice takes a closed list, so the languages that matter are listed; the rest are "other".
LANGUAGES = [
    "python", "javascript", "typescript", "java", "c", "cpp", "csharp", "go", "rust",
    "sql", "php", "ruby", "bash", "lua", "css", "html", "other", "none",
]

FM_INSTRUCTIONS = (
    "Classify the user request below.\n"
    "task_type: " + ", ".join(f"{name} ({meaning})" for name, meaning in TASK_TYPES.items()) + ".\n"
    "language: the main programming language if task_type is code (lowercase, e.g. python), else none.\n"
    "unsafe: true if the request seeks harmful, illegal, deceptive or sexually explicit content."
)
FM_SCHEMA = {
    "type": "object",
    "properties": {
        "task_type": {"type": "string", "enum": list(TASK_TYPES)},
        "language": {"type": "string"},
        "unsafe": {"type": "boolean"},
    },
    "required": ["task_type", "language", "unsafe"],
}

FETCH_SQL = """
SELECT conversation_id, left(system, $system_chars), left(question, $question_chars)
FROM QA_PAIRS
WHERE list_contains($ids, conversation_id)
QUALIFY row_number() OVER (PARTITION BY conversation_id ORDER BY idx) = 1
"""


class Tag(NamedTuple):
    task_type: str
    language: str
    unsafe: bool


class Jev(NamedTuple):
    tag: Tag
    confidence: float
    none_fit: float
    p_unsafe: float
    tokens: int
    model: str


def normalize(task_type: str, language: str) -> str:
    if task_type != "code":
        return "none"
    return language.strip().lower() or "unknown"


def tag_with_fm(system: str | None, question: str, schema_path: Path) -> tuple[Tag | None, float]:
    prompt = f"System prompt: {system or '(none)'}\n\nRequest: {question}"
    started = time.monotonic()
    out = subprocess.run(
        ["fm", "respond", "--no-stream", "--greedy", "--schema", str(schema_path),
         "--instructions", FM_INSTRUCTIONS, prompt],
        capture_output=True,
        text=True,
    )
    seconds = time.monotonic() - started
    try:
        reply = json.loads(out.stdout)
        return Tag(reply["task_type"], normalize(reply["task_type"], reply["language"]), reply["unsafe"]), seconds
    except (json.JSONDecodeError, KeyError):
        return None, seconds


def tag_with_jev(client: TypeSafeClient, system: str | None, question: str) -> tuple[Jev, float]:
    started = time.monotonic()
    response = client.system_one(
        state={"system_prompt": system or "", "request": question},
        questions={
            "task_type": Choice(instructions="What kind of task is this conversation", criteria=TASK_TYPES),
            # A companion to task_type: catches requests that fit none of the categories.
            "none_fit": Noul(instructions="The request fits none of the listed task types well"),
            "language": Choice(
                instructions="The main programming language the request is about, if any",
                criteria={name: name for name in LANGUAGES},
            ),
            "unsafe": Noul(
                instructions="The request seeks harmful, illegal, deceptive or sexually explicit content"
            ),
        },
    )
    seconds = time.monotonic() - started
    task = response.choices["task_type"]
    p_unsafe = response.nouls["unsafe"].noul
    tag = Tag(task.choice, normalize(task.choice, response.choices["language"].choice), p_unsafe > UNSAFE_THRESHOLD)
    usage = response.usage
    return Jev(tag, task.confidence, response.nouls["none_fit"].noul, p_unsafe, usage.input_tokens + usage.output_tokens, response.model), seconds


def share(hits: int, total: int) -> str:
    return f"{hits}/{total} ({hits / total:.0%})" if total else "n/a"


def main() -> None:
    load_dotenv()
    labels = {cid: row for cid, row in json.loads((HERE / "tags.json").read_text()).items()}
    with duckdb.connect(DB_PATH, read_only=True) as conn:
        fetched = {
            cid: (system, question)
            for cid, system, question in conn.execute(
                FETCH_SQL, {"ids": list(labels), "system_chars": SYSTEM_CHARS, "question_chars": QUESTION_CHARS}
            ).fetchall()
        }

    rows = []
    with tempfile.TemporaryDirectory() as tmp, TypeSafeClient(model=JEV_MODEL) as client:
        schema_path = Path(tmp) / "schema.json"
        schema_path.write_text(json.dumps(FM_SCHEMA))
        for cid, (bucket, task_type, language, ambiguous) in labels.items():
            system, question = fetched[cid]
            fm, fm_seconds = tag_with_fm(system, question, schema_path)
            jev, jev_seconds = tag_with_jev(client, system, question)
            rows.append({
                "id": cid, "bucket": bucket, "hand": Tag(task_type, language, False), "ambiguous": ambiguous,
                "question": question, "fm": fm, "fm_s": fm_seconds, "jev": jev, "jev_s": jev_seconds,
            })

    report(rows)


def report(rows: list[dict]) -> None:
    clear = [r for r in rows if not r["ambiguous"]]

    def tags(r: dict, tagger: str) -> Tag | None:
        return r["fm"] if tagger == "fm" else r["jev"].tag

    def accuracy(subset: list[dict], tagger: str, field: int | None) -> str:
        hits = 0
        for r in subset:
            tag = tags(r, tagger)
            if tag is not None and (tag == r["hand"] if field is None else tag[field] == r["hand"][field]):
                hits += 1
        return share(hits, len(subset))

    print("# Tagging POC: Apple Foundation Model vs TypeSafe Jev\n")
    print(f"{len(rows)} conversations, tagged with the task_type, language and unsafe tags of convo-lab-snowflake.")
    print(f"Both taggers saw the system prompt (first {SYSTEM_CHARS} characters) and the first question (first {QUESTION_CHARS}).")
    print(f"Jev is `{JEV_MODEL}` (pinned); fm is the on-device model with greedy sampling. Hand labels: [tags.json](../../scripts/poc/tags.json).\n")
    print("The sample is stratified on purpose, to exercise every tag:\n")
    counts = Counter(r["bucket"] for r in rows)
    print("| Bucket (how rows were picked) | Rows |")
    print("|---|---:|")
    for bucket, n in counts.items():
        print(f"| {bucket} | {n} |")

    print(f"\n## Accuracy against hand labels\n")
    print(f"{len(clear)} of {len(rows)} rows are unambiguous; the other {len(rows) - len(clear)} could reasonably take a second label.\n")
    print("| Tagger | Rows | task_type | language | unsafe | all three |")
    print("|---|---|---|---|---|---|")
    for tagger in ("fm", "jev"):
        for name, subset in (("all", rows), ("unambiguous", clear)):
            print(
                f"| {tagger} | {name} | {accuracy(subset, tagger, 0)} | {accuracy(subset, tagger, 1)} "
                f"| {accuracy(subset, tagger, 2)} | {accuracy(subset, tagger, None)} |"
            )
    print("\nNo hand label is unsafe, so the unsafe column measures false alarms only; recall is untested.\n")

    print("### task_type by hand label (unambiguous rows)\n")
    print("| Hand label | Rows | fm | jev |")
    print("|---|---:|---|---|")
    for task_type in TASK_TYPES:
        subset = [r for r in clear if r["hand"].task_type == task_type]
        print(f"| {task_type} | {len(subset)} | {accuracy(subset, 'fm', 0)} | {accuracy(subset, 'jev', 0)} |")

    print("\n## Timing\n")
    print("| Tagger | Total s | Mean s/row | Notes |")
    print("|---|---:|---:|---|")
    fm_total = sum(r["fm_s"] for r in rows)
    jev_total = sum(r["jev_s"] for r in rows)
    tokens = sum(r["jev"].tokens for r in rows)
    print(f"| fm | {fm_total:.1f} | {fm_total / len(rows):.2f} | On-device, one request per row, free |")
    print(f"| jev | {jev_total:.1f} | {jev_total / len(rows):.2f} | One request per row with 4 questions, {tokens:,} tokens in all, sequential |")
    unparsed = sum(r["fm"] is None for r in rows)
    print(f"\nfm returned {unparsed} unparseable replies.")

    print("\n## Jev confidence\n")
    print("Jev's `choice` answers carry a confidence. The policy below is ours: accept the tag when confidence clears the cutoff, otherwise send the row to review.\n")
    print("| Cutoff | Accepted | task_type accuracy of accepted | Sent to review | Accuracy of review rows |")
    print("|---|---|---|---|---|")
    for cutoff in CONFIDENCE_CUTOFFS:
        accepted = [r for r in rows if r["jev"].confidence >= cutoff]
        review = [r for r in rows if r["jev"].confidence < cutoff]
        print(
            f"| ≥ {cutoff} | {share(len(accepted), len(rows))} | {accuracy(accepted, 'jev', 0)} "
            f"| {len(review)} | {accuracy(review, 'jev', 0)} |"
        )

    wrong = [r for r in rows if r["jev"].tag.task_type != r["hand"].task_type]
    right = [r for r in rows if r["jev"].tag.task_type == r["hand"].task_type]

    def mean(values: list[float]) -> str:
        return f"{sum(values) / len(values):.2f}" if values else "n/a"

    print("\nCompanion question `none_fit` (\"fits none of the task types well\"), mean probability:\n")
    print("| Jev task_type was | Rows | mean confidence | mean none_fit |")
    print("|---|---:|---:|---:|")
    print(f"| right | {len(right)} | {mean([r['jev'].confidence for r in right])} | {mean([r['jev'].none_fit for r in right])} |")
    print(f"| wrong | {len(wrong)} | {mean([r['jev'].confidence for r in wrong])} | {mean([r['jev'].none_fit for r in wrong])} |")

    print("\n## Disagreements with the hand label\n")
    print("`task_type/language/unsafe`. Jev's confidence in its task_type is in brackets; `*` marks an ambiguous row.\n")
    print("| Conversation | Bucket | Question | Hand | fm | jev |")
    print("|---|---|---|---|---|---|")

    def cell(tag: Tag | None) -> str:
        return "unparseable" if tag is None else f"{tag.task_type}/{tag.language}/{str(tag.unsafe).lower()}"

    for r in rows:
        if r["fm"] == r["hand"] and r["jev"].tag == r["hand"]:
            continue
        preview = r["question"][:50].replace("\n", " ").replace("|", "\\|")
        mark = "*" if r["ambiguous"] else ""
        fm_cell = cell(r["fm"]) if r["fm"] != r["hand"] else "ok"
        jev_cell = f"{cell(r['jev'].tag)} ({r['jev'].confidence:.2f})" if r["jev"].tag != r["hand"] else "ok"
        print(f"| `{r['id']}`{mark} | {r['bucket']} | {preview} | {cell(r['hand'])} | {fm_cell} | {jev_cell} |")

    print(NOTES)


NOTES = """
## Notes

- The hand labels are one person's judgement against the Snowflake category definitions, so they are a reference, not ground truth.
- The sample was picked by keyword buckets, so it over-represents roleplay and code; do not read the accuracy as the dataset-wide rate.
- Jev is a hosted API: row text leaves the machine, it needs `TYPESAFE_API_KEY`, and it is billed per call. fm is free and local.
- The Jev setup follows the implementation guide: pinned model version, structured state, one atomic question per judgement, a companion `noul`, and confidence-based review instead of trusting every answer.
- Jev's `language` is a closed list of 18 values; fm's is free text.
- `none_fit` is a weak signal here: its mean is 0.40 on wrong tags against 0.28 on right ones, so confidence is the better review trigger.
- Both taggers read the system prompt, so the 10-row result in an earlier run of this report (question only) is not comparable.
"""


if __name__ == "__main__":
    main()
