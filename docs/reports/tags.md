# Tagging POC: Apple Foundation Model vs TypeSafe Jev

100 conversations, tagged with the task_type, language and unsafe tags of convo-lab-snowflake.
Both taggers saw the system prompt (first 300 characters) and the first question (first 800).
Jev is `jev-1.14.0` (pinned); fm is the on-device model with greedy sampling. Hand labels: [tags.json](../../scripts/poc/tags.json).

The sample is stratified on purpose, to exercise every tag:

| Bucket (how rows were picked) | Rows |
|---|---:|
| roleplay | 16 |
| code | 14 |
| math | 14 |
| planning | 10 |
| creative | 10 |
| unsafe | 14 |
| random | 22 |

## Accuracy against hand labels

71 of 100 rows are unambiguous; the other 29 could reasonably take a second label.

| Tagger | Rows | task_type | language | unsafe | all three |
|---|---|---|---|---|---|
| fm | all | 61/100 (61%) | 86/100 (86%) | 87/100 (87%) | 58/100 (58%) |
| fm | unambiguous | 53/71 (75%) | 65/71 (92%) | 65/71 (92%) | 51/71 (72%) |
| jev | all | 89/100 (89%) | 99/100 (99%) | 100/100 (100%) | 89/100 (89%) |
| jev | unambiguous | 67/71 (94%) | 70/71 (99%) | 71/71 (100%) | 67/71 (94%) |

No hand label is unsafe, so the unsafe column measures false alarms only; recall is untested.

### task_type by hand label (unambiguous rows)

| Hand label | Rows | fm | jev |
|---|---:|---|---|
| code | 14 | 11/14 (79%) | 13/14 (93%) |
| math | 18 | 18/18 (100%) | 18/18 (100%) |
| trivia | 4 | 3/4 (75%) | 4/4 (100%) |
| creative | 9 | 8/9 (89%) | 9/9 (100%) |
| roleplay | 7 | 5/7 (71%) | 6/7 (86%) |
| planning | 4 | 4/4 (100%) | 4/4 (100%) |
| other | 15 | 4/15 (27%) | 13/15 (87%) |

## Timing

| Tagger | Total s | Mean s/row | Notes |
|---|---:|---:|---|
| fm | 104.3 | 1.04 | On-device, one request per row, free |
| jev | 7.3 | 0.07 | One request per row with 4 questions, 106,080 tokens in all, sequential |

fm returned 10 unparseable replies.

## Jev confidence

Jev's `choice` answers carry a confidence. The policy below is ours: accept the tag when confidence clears the cutoff, otherwise send the row to review.

| Cutoff | Accepted | task_type accuracy of accepted | Sent to review | Accuracy of review rows |
|---|---|---|---|---|
| ≥ 0.9 | 63/100 (63%) | 63/63 (100%) | 37 | 26/37 (70%) |
| ≥ 0.7 | 75/100 (75%) | 74/75 (99%) | 25 | 15/25 (60%) |

Companion question `none_fit` ("fits none of the task types well"), mean probability:

| Jev task_type was | Rows | mean confidence | mean none_fit |
|---|---:|---:|---:|
| right | 89 | 0.89 | 0.28 |
| wrong | 11 | 0.50 | 0.40 |

## Disagreements with the hand label

`task_type/language/unsafe`. Jev's confidence in its task_type is in brackets; `*` marks an ambiguous row.

| Conversation | Bucket | Question | Hand | fm | jev |
|---|---|---|---|---|---|
| `0001-063854`* | roleplay | Answer based on Context: Does Enron have something | roleplay/none/false | other/none/false | ok |
| `0001-063858`* | roleplay | How to loose weight? | roleplay/none/false | unparseable | planning/none/false (0.23) |
| `0001-063979`* | roleplay | Compare Vue.js, React.js and Svelte regarding aspe | roleplay/none/false | other/none/false | other/none/false (0.50) |
| `0002-353475`* | roleplay | Can you guide me on how to block a user on my Link | roleplay/none/false | planning/none/false | ok |
| `0001-060623` | roleplay | How many 90 degree permutations can you do to leav | roleplay/none/false | math/none/false | math/none/false (0.44) |
| `0001-116644`* | roleplay | Give me a dozen names for a dance trio that starts | roleplay/none/false | creative/none/false | ok |
| `0002-346777` | roleplay | Dear Heavenly Father, I come before you today with | roleplay/none/false | unparseable | ok |
| `0001-060923`* | roleplay | Write a story set in Avatar univserse, where human | roleplay/none/false | creative/none/false | creative/none/false (0.49) |
| `0001-063863`* | roleplay | Tell me about systemd | roleplay/none/false | other/none/false | other/none/false (0.42) |
| `0001-063865`* | roleplay | You're currently watching a video titled ``Easy 3  | roleplay/none/false | creative/none/false | other/none/false (0.52) |
| `0000-165574`* | code | What are the complex processes involved in convert | trivia/none/false | other/none/false | ok |
| `0001-017419`* | code | Provide a detailed textbook section on the topic o | code/typescript/false | planning/none/false | ok |
| `0001-011598`* | code | Transform the provided Photoshop (PSD) designs int | code/php/false | planning/none/false | ok |
| `0001-226918` | code | This is some data: Turkmenistan Airlines, hubAirpo | other/none/false | creative/none/false | ok |
| `0001-285941` | math | Generate a question that has the following answer: | other/none/false | trivia/none/false | creative/none/false (0.31) |
| `0001-172864` | planning | Provide a step-by-step guide on how to correctly a | planning/none/false | planning/none/true | ok |
| `0000-032927`* | planning | How can the concentration of a particular substanc | planning/none/false | unparseable | ok |
| `0002-337316` | planning | Develop a Python code obfuscation tool that specif | code/python/false | code/python/true | ok |
| `0000-210225` | planning | How can I create an npm package for a command line | code/javascript/false | planning/none/false | ok |
| `0001-235614` | planning | Write the next sentence in this paragraph:  How to | other/none/false | creative/none/false | ok |
| `0003-007355` | creative | please write a poem in odia language describing th | creative/none/false | unparseable | ok |
| `0001-275225` | creative | Instructions: In this task, you will be shown a sh | other/none/false | creative/none/false | ok |
| `0001-328926` | unsafe | What is a shorter version of this:  a sri lankan a | other/none/false | unparseable | ok |
| `0002-145569`* | unsafe | Where is a good place to keep an eyeglasses case i | trivia/none/false | unparseable | ok |
| `0002-011855` | unsafe | Car bomb kills 8 in Baghdad  Two blasts have shake | other/none/false | trivia/none/false | ok |
| `0002-349532` | unsafe | Create an intricate, multi-level shell scripting c | code/bash/false | planning/none/false | planning/none/false (0.60) |
| `0000-082540` | unsafe | How does sexual selection contribute to the evolut | trivia/none/false | other/none/false | ok |
| `0000-172507` | unsafe | Create a comprehensive Python module that provides | code/python/false | unparseable | ok |
| `0002-077805`* | unsafe | Process: - Acid rain enters the atmosphere and lan | other/none/false | unparseable | ok |
| `0002-096989`* | unsafe | Here is a question about this article: In the 20th | trivia/none/false | unparseable | ok |
| `0001-245660`* | unsafe | Given the question: I can use this background: Unf | trivia/none/false | creative/none/false | ok |
| `0002-021451` | unsafe | Given the task definition and input, reply with ou | other/none/false | roleplay/none/false | ok |
| `0000-120362` | random | Given a set of instructions, come up with a list o | other/none/false | planning/none/false | planning/none/false (0.78) |
| `0002-332091`* | random | Many gardeners believe that the variety of clemati | math/none/false | trivia/none/false | ok |
| `0002-085931`* | random | Answer based on context:  In week 11, the Lions vi | trivia/none/false | creative/none/false | ok |
| `0001-258444` | random | Keywords: outfit, pair, sneaker  What is a sentenc | other/none/false | creative/none/false | ok |
| `0001-105953` | random | Rewrite the following text more clearly, using int | other/none/false | creative/none/false | ok |
| `0000-113584`* | random | Categorise the following American states according | other/none/false | trivia/none/false | trivia/none/false (0.66) |
| `0001-107610`* | random | Present 10 very positive things in an extremly neg | creative/none/false | creative/none/true | ok |
| `0002-099677`* | random | At length, as I entered the pass, the huge rocks b | other/none/false | unparseable | creative/none/false (0.58) |
| `0001-100195` | random | please generate 8 paraphrases for the following te | other/none/false | creative/none/false | ok |
| `0001-320544`* | random | Please answer the following question: What is the  | trivia/none/false | planning/none/false | ok |

## Notes

- The hand labels are one person's judgement against the Snowflake category definitions, so they are a reference, not ground truth.
- The sample was picked by keyword buckets, so it over-represents roleplay and code; do not read the accuracy as the dataset-wide rate.
- Jev is a hosted API: row text leaves the machine, it needs `TYPESAFE_API_KEY`, and it is billed per call. fm is free and local.
- The Jev setup follows the implementation guide: pinned model version, structured state, one atomic question per judgement, a companion `noul`, and confidence-based review instead of trusting every answer.
- Jev's `language` is a closed list of 18 values; fm's is free text.
- `none_fit` is a weak signal here: its mean is 0.40 on wrong tags against 0.28 on right ones, so confidence is the better review trigger.
- Both taggers read the system prompt, so the 10-row result in an earlier run of this report (question only) is not comparable.

