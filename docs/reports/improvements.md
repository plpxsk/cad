# Agent and search results

## Category questions

The roleplay answer now identifies the longest conversation and all three conversations tied for second place. I checked the message counts and opening prompts directly in DuckDB.

| Check | Before | After |
|---|---|---|
| Longest roleplay | Dana Scully and Javier Esposito at 51 messages | Bastion (`0002-346835`) at 59 |
| Cutoff | Missed Shape Master and included a 49-message conversation | Dana Scully, Javier Esposito and Shape Master all at 51 |
| Definition | Implicit keyword filter | Named four system prompt patterns and checked conversation excerpts |
| Tool calls | 6 | 5 |

The earlier result comes from the [original roleplay investigation](../plans/categories.md). The live check used the same question. The prompt patterns can still miss roleplay introduced later in a conversation.

The first math check ranked an unrelated data visualization question first because it mentioned a Mathematics grade. After the instruction to exclude false positives, the repeat check returned math programming tasks about nonagonal numbers and primes. It stated its definition and acknowledged limited coverage. Neither run establishes a dataset-wide maximum for math.

## Tool limit

A regression test simulates two batches requesting five and three tools. The previous loop would execute eight. The new loop executes six, records six steps, and returns a limit message for each skipped request so the model can finish.

## Quick evals

The saved baselines and both early runs passed all 12 SQL cases and all 9 hard cases. These are single runs of the automated checks with `gpt-6-luna` at low effort. They do not grade answer quality with an LLM judge.

| Run | SQL mean input tokens | Hard mean input tokens | SQL mean task time | Hard mean task time |
|---|---:|---:|---:|---:|
| Saved baseline | 1,308 | 2,261 | 1.9 s | 2.3 s |
| Budget and category guidance | 1,475 | 2,594 | 2.2 s | 2.3 s |
| Explicit exclusion of false positives | 1,497 | 2,746 | 1.6 s | 3.3 s |

The extra guidance increased input tokens. Task times varied between runs, so the timings give no clear evidence of a speed change.

## Original 20-query search comparison

**Hybrid search found 10 more relevant hits across the 10 paraphrase queries and lost two across the 10 exact-term queries.** It is available through `cad agent --hybrid`. BM25 remains the default for its exact-term performance, full coverage and lack of embedding costs.

All three methods searched the same 50,000 pairs. The comparison rebuilt BM25 on that sample and reused one set of query vectors. Hybrid search combined the top 50 from each method by reciprocal rank fusion.

| Method | Exact precision@8 | Paraphrase precision@8 | Overall precision@8 | Mean reciprocal rank | Mean search time |
|---|---:|---:|---:|---:|---:|
| BM25 | 62.50% | 33.75% | 48.13% | 0.788 | 44 ms |
| Vector | 53.75% | 48.75% | 51.25% | 0.771 | 56 ms |
| Hybrid | 60.00% | 46.25% | 53.13% | 0.810 | 73 ms |

Hybrid search returned five relevant pirate examples where BM25 returned two. The email regular expression query went from four relevant hits to two. All three methods missed the linked-list paraphrase.

Precision counts hits satisfying each case's SQL condition and divides by eight, even if the tool's character limit shortens the list. Reciprocal rank rewards an early first match. The SQL conditions approximate relevance and can miss good answers. Timings exclude index construction and the query embedding request. Twenty queries give limited evidence about other topics.

### Coverage and cost

The local BM25 run over all 1,011,846 pairs scored 60.6% precision@8 and 0.752 mean reciprocal rank on the expanded suite. The saved baseline covers only nine queries. Neither the original baseline nor the full database run is directly comparable to the three sample scores above.

The CLI searches the full keyword index and adds semantic matches from the embedded subset. Only about 4.9% of pairs have vectors. The sample comparison does not establish a gain for this mixed coverage. The CLI integration test used mocked OpenAI calls and real DuckDB retrieval. The live hybrid agent check was blocked by automatic approval review.

The sample used 17,295,147 input tokens with [text-embedding-3-small](https://developers.openai.com/api/docs/models/text-embedding-3-small) at 512 dimensions. At $0.02 per million tokens the estimated embedding cost was $0.35, excluding agent runs. All 50,000 ids were unique with non-null vectors. A second estimate found zero uncached tokens.

## Follow-up with 40 queries

The expanded suite has 20 exact-term queries and 20 paraphrases. Both runs below used local BM25 on all 1,011,846 pairs with the same query set and relevance conditions.

| Tool output | Relevant hits out of 320 | Precision@8 | Mean reciprocal rank |
|---|---:|---:|---:|
| Shared 4,000-character limit | 197 | 61.6% | 0.801 |
| Eight individually shortened pairs | 232 | 72.5% | 0.804 |

The tool returned **35 more relevant hits** because the shared character limit previously removed entire rows. BM25 ranking stayed the same. This eval scores pair ids, so it cannot tell whether the new match-centered excerpts improved the final answers. Longer results may increase agent input tokens.

The hard suite also grew to 40 cases. All reference queries and example conditions were checked against DuckDB. The earlier nine-case agent scores do not cover the new cases.

### Reproduce the current suite

With the database built, run `make estimate` and `make vectors` to prepare the sample. The build pays for uncached inputs. Run `python -m evals.run search --compare` for the three-way comparison with paid query embeddings. Run `python -m evals.run search` for local full-database BM25.

## Ranking baseline on all 40 queries

Before revising the relevance rules, full-database BM25 returned 232 relevant results in 320 slots. Exact-term precision was 90.0% and paraphrase precision was 55.0%. Mean reciprocal rank was 0.804. The saved quick search baseline now covers all 40 queries.

Manual inspection found three identical questions among the eight gravity results. The pirate roleplay check accepted a request for a pirate story, and the detective check accepted a factual question about Sherlock Holmes. These errors affect the measurement even when retrieval returns exactly what the scoring rule asks for.

### Revised relevance checks

The revised rules require roleplay intent for pirate and detective prompts, check multiple parts of prompts such as autumn haiku, and allow descriptions of algorithms and recurrences without their names. The new unique precision metric gives credit only once per relevant question after trimming and lowercasing. The same BM25 results now score 70.9% precision, 68.1% unique precision and 0.779 mean reciprocal rank. This change comes entirely from grading. SQL rules remain proxies for human judgments.

### Ranking experiments

I compared the top 50 candidates for each query on the full database with the same revised relevance rules. I tested conversation deduplication separately. It changed no top-eight results, since repeated questions belonged to different conversations.

| Ranking | Relevant hits / 320 | Distinct questions / 320 | Mean reciprocal rank |
|---|---:|---:|---:|
| Original BM25 | 227 | 309 | 0.779 |
| Original BM25, distinct questions | 225 | 320 | 0.780 |
| Double question weight | 233 | 307 | 0.792 |
| Double question weight, distinct questions | 232 | 320 | 0.794 |

The last configuration returned 14 more distinct relevant questions than baseline (232 versus 218). It gives up one relevant hit compared with weighting alone to avoid repeated prompts. The normal search eval confirmed the result. This small suite was used for tuning, so the gain needs validation on fresh queries. Hybrid search uses the revised keyword ranking, but its relative performance has not been remeasured.

## Conversation categories

I reviewed 45 opening requests in hash order and the endings of 10 long requests. The sample included algebra word problems, debugging requests, sentence editing, passage questions, sentiment classification and character chat. The earlier seven-way prototype grouped several distinct language tasks into “other.” The [new taxonomy](../../cad/categories.py) separates translation, editing, summarization, reading, extraction and classification. It assigns one primary task, so a request to translate a math problem should count as translation.

The final line of a long prompt often specifies the task. For example, a build log ended with a request to fix the error and a long review ended with a sentiment question. The Jev input keeps both ends of long questions. A local check confirmed that the default sample contains 100 unique conversations. The previous prototype’s accuracy applies only to its own categories.

## Live verification

The first 40-case hard run passed **34/40 cases (85%)** on all applicable automated checks. It ran before the sample tags were installed. The roleplay answer included Bastion and all three ties. This run used the quick checks without the LLM judge.

| Failed case | Review |
|---|---|
| Missing conversation | The agent correctly reported that the supplied id did not exist. The grader expected a zero-count row and rejected the repeated id. |
| Top message ties and top human turns | Both answers selected the correct results from ten candidates. The grader expected the SQL itself to return only the winners. |
| Prompt breakdown | All three counts were correct. SQL returned three rows and the reference used three columns. |
| SQL in answer only | Whole-word matching found 4,077 pairs. The reference counted substrings and found 3,919. The question should specify the convention. |
| Missing system share | The agent counted empty prompts as missing and reported 67.76%. Only 25.00% lack a system message entirely. |

The saved baseline retains the original scores. The four grading mismatches suggest testing the final answer separately from the shape of the SQL result.

### Jev sample

The first build made 100 calls to Jev 1.14.0 and stored 100 distinct conversation labels. Math (32), programming (14), classification (13) and knowledge (10) were the largest groups. The sample also contained creative (8), reasoning (6), reading (5), planning (3), editing (3), translation (3), extraction (2) and roleplay (1).

Mean reported confidence was 0.878, with 17 labels below 0.70. I reviewed the eight lowest-confidence examples. Finding a misspelling could fit editing or extraction, and the engine comparison request combined a factual table with creative writing. These labels describe the opening task only. Confidence does not measure verified accuracy, and these counts cover just the sample.
