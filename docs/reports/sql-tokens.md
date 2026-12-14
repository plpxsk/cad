# Hermes SQL token baseline

On December 14, 2026, reading one wide QA pair cost **2,134 tokens**, 61% more than
`SELECT 1`. Counting all 1,011,846 QA pairs added just 20 tokens. For this workload,
the amount of text returned to the agent mattered more than the number of records counted.

| Query | SQL rows → delivered | JSON characters | First input | Follow-up input | Combined output | Total tokens |
|---|---:|---:|---:|---:|---:|---:|
| SELECT 1 | 1 → 1 | 10 | 632 | 670 | 25 | 1,327 |
| COUNT(*) on QA_PAIRS | 1 → 1 | 27 | 636 | 682 | 29 | 1,347 |
| Message counts by conversation | 20 → 20 | 1,100 | 649 | 1,078 | 42 | 1,769 |
| QA_PAIRS column descriptions | 7 → 7 | 805 | 640 | 929 | 33 | 1,602 |
| First 50 QA pairs by ID, all fields | 50 → 1 | 3,497 | 642 | 1,457 | 35 | 2,134 |

The SQL tool drops whole rows to fit 4,000 characters. Only the first wide row
fit. For comparisons across conversations, select IDs and short excerpts so
more examples reach the model. The schema case uses DuckDB DESCRIBE inside a
SELECT to fit the tool's query wrapper. Hermes has seven QA fields, so this
case measures a smaller schema than the 175-row example.

## How to compare future runs

Run `python -m evals.tokens > candidate.json` from the project root with the
Hermes database and API key configured. Compare medians by case with the
[15 recorded trials](../../evals/baselines/sql-tokens.json). Check delivered
rows and character counts alongside totals to spot lost data.

Each trial started a fresh CAD agent conversation with gpt-6-luna at low
effort, supplied the SQL and requested only OK. All three repetitions per
case had identical token totals. Each made one verified SQL call between two
model requests. The follow-up includes conversation history and tool output.
These totals include both requests and measure a controlled exchange.
Open-ended SQL generation, retries and substantive answers can add tokens.

Cached input is included once in the totals. In rounds two and three, the
grouped and wide cases respectively recorded 1,075 and 1,454 cached tokens
per trial. All other samples recorded zero. Compare cache usage separately
when estimating spend.

## Natural-language questions

The agent wrote its own SQL and answered normally in [nine additional trials](../../evals/baselines/questions.json).
Each question comes from the SQL or hard evaluation suite. Each trial used
one SQL call and two model requests. All nine SQL results matched the local
reference queries. The check covers the returned number, not the final wording.

| Question | Hermes result | Median total tokens | Range |
|---|---:|---:|---:|
| How many questions mention Python, ignoring case? | 36,671 | 1,355 | 1,347–1,362 |
| How many conversations have exactly three human questions? | 1,470 | 1,401 | 1,400–1,415 |
| What is the average number of messages per conversation, rounded to two decimals? | 2.86 | 1,410 | 1,410–1,410 |

The medians were 8 to 63 tokens above the fixed COUNT(*) trial. Even the
two queries that grouped messages or questions by conversation returned
just one number. Their small results kept follow-up inputs short. The prompts
also differed, so the gap cannot be attributed solely to writing SQL.

With the eval dependencies installed, run
`python -m evals.tokens --questions > questions.json`. This suite stops
before the follow-up if a tool returns anything beyond the expected numeric
aggregate. It covers successful single-value answers. Budget separately for
example retrieval, retries and multi-step analysis.
