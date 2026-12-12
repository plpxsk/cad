# Agent: questions about categories that aren't columns

- Status: prompt and table notes implemented. Local SQL confirmed the ranking below. The live roleplay check found Bastion and all three ties. The math check disclosed a borderline keyword match but ranked it first, so the instructions now explicitly exclude false positives. A repeat math check excluded unrelated results and stated the limits of its text search.
- Found: 2026-12-04, in an ad-hoc run of `cad agent`.
- Problem: when a question names a category the data has no column for (roleplay, math, coding, …), the agent picks a keyword definition without saying so, and can give a confident but incomplete answer.

## The finding

```bash
cad agent "Which roleplay conversations are the longest? Give message counts and a one-line description for the top 3."
```

The agent answered (6 tool calls, 14.5 s):

| conversation | messages | description |
|---|---|---|
| `0002-346737` | 51 | Dana Scully, X-Files style |
| `0002-346460` | 51 | Javier Esposito, robbery case |
| `0002-345893` | 49 | Tulugaq, a raven spirit |

Checked by hand against the system prompts of the longest conversations:

| conversation | messages | system prompt starts |
|---|---|---|
| `0002-346835` | **59** | "Pretend to be Bastion, … from the game Overwatch" |
| `0002-347098` | 51 | "Act as Shape Master from the Video Games …" |
| `0002-346460` | 51 | "Act as Javier Esposito …" |
| `0002-346737` | 51 | "Roleplay as Dana Scully …" |

So the real top 3 is Bastion (59) and then a three-way tie at 51. The agent missed the longest one and one of the ties. It also said "tied at 51 messages" and then listed a 49.

## Why it went wrong

- **Keyword definition.** It filtered on the words "roleplay", "role-play" and "role playing", so it missed conversations set up with "Pretend to be …" or "Act as …".
- **Too-loose first try.** Matching those words in answers too pulled in a Korean presentation on social learning theory. Two tool calls went to noticing and redoing this, so it hit the 6-call limit.
- **Unstated definition.** The answer didn't say how "roleplay" was defined, so the user couldn't tell the list was incomplete.

## Proposed changes

| Change | Where | Effect |
|---|---|---|
| When a category isn't a column, state the definition used in the answer, and check that the top results really fit before answering | Agent prompt in `cad/agent.py` | General: helps every category question |
| Note that character roleplay is usually set up in the system prompt: "Pretend to be X", "Act as X", "Roleplay as X", "You are <Name>" | Table notes in `cad/tools.py` | Specific: fixes this question, but makes it a weaker test |

A sturdier option for later is to tag conversations with a category during `make data` (with rules or a cheap LLM pass) and give the agent a real column. That moves the definition out of each answer and into one place that can be checked.

## Check

- Re-run the question above; the answer should list Bastion (59) first and say how roleplay was defined.
- Try another category, e.g. "Which math conversations have the longest answers?", to see whether the general rule helps.
