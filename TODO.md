# TODO

## P1 — Simplify the agent and fix known errors

- [ ] Consider making search entirely opt-in. Compare a SQL-only default with the current agent on counts and example-finding questions in both execution modes. Check answer quality, tool selection and input tokens before changing the default.
- [ ] Run the same SQL questions in direct and code mode. Adapt the grader to check queries executed inside scripts, then compare accuracy, token usage, latency and SQL calls.
- [ ] Fix `missing_system_share`. Count conversations with no system message separately from those with an empty prompt. Add a regression test covering all three prompt states. The expected share is 25.00%, not 67.76%.
- [ ] Replay the [saved hard cases](evals/baselines/hard.json) locally. Accept correct final answers when SQL fetched extra candidates, returned counts vertically, or found no matching conversation. Test that wrong counts, omitted ties and invented citations still fail.
- [ ] Clarify whether `answer_only_sql` counts standalone words or substrings such as SQLite. Align the question, count and example checks, then review all six failures against the [original results](docs/reports/improvements.md#live-verification).

## P2 — Improve reporting and validate tags and search

- [ ] Show `Run.sql_calls` alongside model steps in the CLI and eval summaries. Verify that a script running three queries reports one step and three SQL calls.
- [ ] Hand-label the 100 sampled conversations using the [category definitions](cad/categories.py). Compare against Jev by category and confidence, including the 17 predictions below 0.70. Record ambiguous cases separately.
- [ ] Add agent evals for tagged questions. Check that answers distinguish sample counts from dataset totals and explain how the opening task was classified.
- [ ] Test the new ranking on fresh exact-term and paraphrase queries. Compare BM25, vector and hybrid search on the same pairs. Measure distinct relevant hits, first-match rank and latency.

## P3 — Decide what to scale

- [ ] Revisit [search controls and result depth](#search-controls-and-result-depth) in direct and code mode. Compare fixed ranking with optional semantic fallback and test whether scripts benefit from more candidates.
- [ ] Estimate the cost of wider tag and embedding coverage separately. Use the validation results to decide which builds justify the expense and whether hybrid search should become the default.
- [ ] Measure agent input tokens and latency with eight search excerpts and category notes. Try shorter excerpts if answer quality holds.

## Completed

- [x] Saved a [40-case hard baseline](evals/baselines/hard.json). The first live run passed 34/40 before tags were installed. Review found four grading mismatches, one ambiguous question and one incorrect answer.
- [x] Built [Jev tagging](scripts/data/tags.py) with 14 primary categories, confidence scores and a resumable cache. The first build tagged 100 distinct conversations. Accuracy remains unverified.
- [x] Expanded search evaluation to 40 queries and added distinct-question precision. Doubling question weight and removing duplicate prompts raised unique precision@8 from 68.1% to 72.5% on the tuning suite.
- [x] Kept up to eight search hits with match-centered excerpts and flagged partial SQL results.
- [x] Added [opt-in hybrid search](docs/plans/search.md) with reciprocal rank fusion and 50,000 cached embeddings. BM25 remains the default.
- [x] Added [category guidance](docs/plans/categories.md). The live roleplay check found Bastion at 59 messages and all three ties at 51.
- [x] Enforced the six-call budget within parallel batches and added a regression test.

See the [comparison report](docs/reports/improvements.md) for methods, results and limitations.

## Search controls and result depth

Both modes expose `search(query)`. The caller chooses ranking once per question.
Local BM25 is the default and searches all QA pairs, weighting questions twice as
heavily as answers. `--hybrid` adds semantic matches from the embedded sample
(50,000 pairs by default). It requires `make vectors` and an OpenAI embedding
request per search. Vector-only ranking is available in [tools](cad/tools.py)
and search evals, but the agent cannot select it.

[Ranking](cad/search.py) takes up to 50 candidates per source. Hybrid combines
them using reciprocal rank fusion. Both execution modes return up to eight
distinct questions with excerpts. Direct calls send hits to the model. Scripts
can filter them locally and print up to 4,000 characters per script.

Start with local BM25 to isolate the effect of candidate depth. Compare answer
quality, model input tokens and latency. For later hybrid trials, count embedding
requests separately and record sample coverage so the cost of fallback is clear.
