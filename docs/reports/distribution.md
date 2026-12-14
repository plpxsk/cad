# Hermes conversation lengths · 21 buckets

The final Markdown table took **432–433 output tokens** across five independent
runs with gpt-6-luna at low effort. All 105 rows matched the reference counts
and percentages, including empty buckets and the combined 21+ bucket.

| Trial | Input | SQL call output | Table output | All output | Total |
|---|---:|---:|---:|---:|---:|
| 1 | 2,411 | 277 | 432 | 709 | 3,120 |
| 2 | 2,404 | 270 | 432 | 702 | 3,106 |
| 3 | 2,500 | 366 | 433 | 799 | 3,299 |
| 4 | 2,413 | 279 | 432 | 711 | 3,124 |
| 5 | 2,482 | 348 | 432 | 780 | 3,262 |
| **Median** | **2,413** | **279** | **432** | **711** | **3,124** |

Each run used two model requests and one SQL call. Cached input and reasoning
were zero throughout. The first request generated the SQL call. The second
included the query and result in context and produced the table. Longer SQL
therefore affected both input and output totals.

For future comparisons, track the second request's output to measure table
generation and the full total to measure the agent workflow. Check accuracy
before comparing token counts.

Run `python -m evals.distribution > candidate.json` with Hermes and the API key
configured. The [standalone baseline](../../evals/baselines/distribution.json)
includes the prompt, reference rows, SQL, responses and per-request usage.
