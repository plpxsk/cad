# Apple Foundation Model vs current agent: SQL accuracy

12 questions with a reference query; a pass means the final SQL returns the same rows.

| System | Passed | Accuracy | Avg seconds |
|---|---|---|---|
| fm | 6/12 | 50% | 1.7 |
| agent | 12/12 | 100% | 2.1 |

## Findings

Where the on-device model went wrong:

- Invalid SQL (3 of 12): an aggregate in `WHERE`, a nested aggregate over a window function, and one reply cut off after `SELECT COUNT(DISTINCT pair_id)`.
- Wrong answer (3 of 12): `GROUP BY` mixed with `COUNT(DISTINCT …)` instead of a subquery, and `system IS NOT NULL` when the question meant a non-empty prompt.
- What it got right: single-table counts, `length()` and `ILIKE` filters, and scalar aggregates.

Caveats:

- Sample size: 12 questions is a small sample, so read the numbers as a rough picture.
- Unfair to fm: it gets one attempt with no tool loop, while the agent can retry on errors. Letting fm retry on an error would be a quick next experiment.
- Run it yourself: the script needs `OPENAI_API_KEY` in `.env` and the `fm` CLI.

| Question | fm | agent |
|---|---|---|
| How many conversations are there? | pass | pass |
| How many conversations have more than 4 messages? | error | pass |
| How many human messages are there? | error | pass |
| What is the average answer length in characters? | pass | pass |
| How many conversations have a non-empty system prompt? | wrong | pass |
| What is the largest number of messages in a single conversation? | error | pass |
| How many QA pairs have an answer longer than 2000 characters? | pass | pass |
| How many conversations have exactly 2 messages? | wrong | pass |
| How many questions mention python, ignoring case? | pass | pass |
| How many distinct system prompts are there? | pass | pass |
| How many conversations have more than one human question? | wrong | pass |
| What is the shortest non-empty question length in characters? | pass | pass |

## SQL

| Question | System | Result | SQL |
|---|---|---|---|
| How many conversations are there? | fm | pass | `SELECT COUNT(DISTINCT conversation_id) FROM QA_PAIRS` |
| How many conversations are there? | agent | pass | `SELECT count(DISTINCT conversation_id) AS conversations FROM MESSAGES` |
| How many conversations have more than 4 messages? | fm | error | `SELECT COUNT(DISTINCT conversation_id) FROM MESSAGES WHERE COUNT(*) > 4;` |
| How many conversations have more than 4 messages? | agent | pass | `SELECT count(*) AS conversations_more_than_4_messages FROM ( SELECT conversation_id FROM MESSAGES GROUP BY conversation_id HAVING count(*) > 4 )` |
| How many human messages are there? | fm | error | `SELECT COUNT(DISTINCT pair_id)` |
| How many human messages are there? | agent | pass | `SELECT count(*) AS human_messages FROM MESSAGES WHERE role = 'human'` |
| What is the average answer length in characters? | fm | pass | `SELECT AVG(length(answer)) FROM QA_PAIRS;` |
| What is the average answer length in characters? | agent | pass | `SELECT round(avg(length(answer)), 2) AS average_answer_length_chars FROM QA_PAIRS` |
| How many conversations have a non-empty system prompt? | fm | wrong | `SELECT COUNT(DISTINCT conversation_id) FROM QA_PAIRS WHERE system IS NOT NULL;` |
| How many conversations have a non-empty system prompt? | agent | pass | `SELECT count(DISTINCT conversation_id) AS conversations FROM QA_PAIRS WHERE system IS NOT NULL AND system <> '';` |
| What is the largest number of messages in a single conversation? | fm | error | `SELECT MAX(COUNT(*) OVER (PARTITION BY conversation_id)) AS max_messages FROM MESSAGES;` |
| What is the largest number of messages in a single conversation? | agent | pass | `SELECT max(message_count) AS largest_message_count FROM ( SELECT conversation_id, count(*) AS message_count FROM MESSAGES GROUP BY conversation_id )` |
| How many QA pairs have an answer longer than 2000 characters? | fm | pass | `SELECT COUNT(*) FROM QA_PAIRS WHERE LENGTH(answer) > 2000;` |
| How many QA pairs have an answer longer than 2000 characters? | agent | pass | `SELECT count(*) AS qa_pairs FROM QA_PAIRS WHERE length(answer) > 2000` |
| How many conversations have exactly 2 messages? | fm | wrong | `SELECT COUNT(DISTINCT conversation_id) FROM MESSAGES GROUP BY conversation_id HAVING COUNT(*) = 2;` |
| How many conversations have exactly 2 messages? | agent | pass | `SELECT count(*) AS conversations_exactly_2_messages FROM ( SELECT conversation_id FROM MESSAGES GROUP BY conversation_id HAVING count(*) = 2 )` |
| How many questions mention python, ignoring case? | fm | pass | `SELECT COUNT(CASE WHEN LOWER(question) LIKE '%python%' THEN 1 ELSE NULL END) FROM QA_PAIRS;` |
| How many questions mention python, ignoring case? | agent | pass | `SELECT count(*) AS question_count FROM QA_PAIRS WHERE contains(lower(question), 'python')` |
| How many distinct system prompts are there? | fm | pass | `SELECT COUNT(DISTINCT system) FROM QA_PAIRS` |
| How many distinct system prompts are there? | agent | pass | `SELECT count(DISTINCT system) AS distinct_system_prompts FROM QA_PAIRS` |
| How many conversations have more than one human question? | fm | wrong | `SELECT COUNT(DISTINCT conversation_id) FROM QA_PAIRS WHERE system IS NULL AND question IS NOT NULL GROUP BY conversation_id HAVING COUNT(CASE WHEN question IS NOT NULL THEN 1 END) > 1;` |
| How many conversations have more than one human question? | agent | pass | `SELECT count(*) AS conversations_with_multiple_human_questions FROM ( SELECT conversation_id FROM MESSAGES WHERE role = 'human' GROUP BY conversation_id HAVING count(*) > 1 )` |
| What is the shortest non-empty question length in characters? | fm | pass | `SELECT MIN(LENGTH(CASE WHEN question IS NOT NULL THEN question ELSE '' END)) AS shortest_non_empty_question_length FROM QA_PAIRS WHERE question IS NOT NULL;` |
| What is the shortest non-empty question length in characters? | agent | pass | `SELECT min(length(question)) AS shortest_nonempty_question_length FROM QA_PAIRS WHERE question <> '';` |
