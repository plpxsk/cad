# TODO

## P1 — Fix known answer and grading errors

- [ ] Fix `missing_system_share`. Count conversations with no system message separately from those with an empty prompt. Add a regression test covering all three prompt states. The expected share is 25.00%, not 67.76%.
- [ ] Replay the [saved hard cases](evals/baselines/hard.json) locally. Accept correct final answers when SQL fetched extra candidates, returned counts vertically, or found no matching conversation. Test that wrong counts, omitted ties and invented citations still fail.
- [ ] Clarify whether `answer_only_sql` counts standalone words or substrings such as SQLite. Align the question, count and example checks, then review all six failures against the [original results](docs/reports/improvements.md#live-verification).

## P2 — Validate tags and search quality

- [ ] Hand-label the 100 sampled conversations using the [category definitions](cad/categories.py). Compare against Jev by category and confidence, including the 17 predictions below 0.70. Record ambiguous cases separately.
- [ ] Add agent evals for tagged questions. Check that answers distinguish sample counts from dataset totals and explain how the opening task was classified.
- [ ] Test the new ranking on fresh exact-term and paraphrase queries. Compare BM25, vector and hybrid search on the same pairs. Measure distinct relevant hits, first-match rank and latency.

## P3 — Decide what to scale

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
