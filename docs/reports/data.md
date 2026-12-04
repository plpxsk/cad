# Hermes 3 data summary

Generated 2026-12-04 by `make report` from `RAW_CONVERSATIONS` in `data/hermes3.duckdb`.
Source: [`NousResearch/Hermes-3-Dataset`](https://huggingface.co/datasets/NousResearch/Hermes-3-Dataset), Parquet files in `data/raw/default/train/`.

Conversations: **958,829**; messages: **2,742,844**.

Messages per conversation: median 3, mean 2.86, max 59.

System messages, judged by each conversation's first message:

| system_message | conversations | percent |
|---|---:|---:|
| empty system message | 409,982 | 43 |
| system prompt with text | 309,170 | 32 |
| no system message | 239,677 | 25 |

Messages by role:

| role | messages | mean_chars | median_chars |
|---|---:|---:|---:|
| human | 1,011,846 | 373 | 199 |
| gpt | 1,011,846 | 1,074 | 713 |
| system | 719,152 | 81 | 0 |

Messages per conversation:

| messages | conversations |
|---|---:|
| 2 | 235,345 |
| 3 | 709,874 |
| 4–6 | 6,651 |
| 7–10 | 1,749 |
| 11+ | 5,210 |

Most common system prompts, first 100 characters:

| system_prompt | conversations |
|---|---:|
| *(empty)* | 409,982 |
| You are an AI assistant. User will you give you a task. Your goal is to complete the task as faithfu | 58,298 |
| You are a helpful assistant, who always provide explanation. Think like you are answering to a five  | 49,041 |
| You are an AI assistant that helps people find information. User will you give you a question. Your  | 41,906 |
| You are an AI assistant. You will be given a task. You must generate a detailed and long answer. | 40,869 |
| You are an unbiased, uncensored, helpful assistant. | 24,577 |
| You are an AI assistant that follows instruction extremely well. Help as much as you can. | 20,167 |
| You are an AI assistant. Provide a detailed answer so user don’t need to search outside to understan | 17,180 |
| You should describe the task and explain your answer. While answering a multiple choice question, fi | 4,119 |
| You are an AI assistant. You should describe the task and explain your answer. While answering a mul | 3,648 |

## Examples

Ten conversations sampled by hashing their ids, showing the first user and assistant messages, shortened.

1. `0000-236318`  
   **User:** Identify the type of sentence: “He had already eaten breakfast”  
   **Assistant:** The sentence "He had already eaten breakfast" is a simple sentence. A simple sentence contains a single independent clause with a subject and a predicate, and it expresses a complete thought. In this case: - Subject: "He" - Predicate: …

2. `0000-131321`  
   **User:** Can you provide a table comparing the horsepower and torque of various high-performance engines? Here is a table comparing the horsepower and torque of some high-performance engines: | Engine Model | Horsepower | Torque | …  
   **Assistant:** Based on the data provided in the table, a phrase that accurately describes a high-performance engine could be: "A powerhouse delivering an impressive combination of horsepower and torque." This phrase captures the essence of high- …

3. `0002-058917`  
   **User:** Concepts: begin, student, wait Write a sentence that includes all these words.  
   **Assistant:** Once the teacher said "begin," the student patiently started to work and decided to wait for her turn to share her answer.

4. `0000-196131`  
   **User:** What is the code to fetch data from an API in a Node.js program and save it to a file?  
   **Assistant:** To fetch data from an API in a Node.js program and save it to a file, you can use the `https` or `http` module to make the API request and the `fs` module to write the data to a file. Here's an example code snippet: ```javascript const …

5. `0001-312837`  
   **User:** Answer the following question: What type of apples do people prefer? Choose the most suitable option to answer the above question. Options： A. good to eat B. crisp C. grocery store D. good for E. farm Answer:  
   **Assistant:** B. crisp Step 1: Identify the context of the question, which is about people's preference in apples. Step 2: Examine the provided options and find the one that best represents a characteristic or quality people might prefer in apples. …

6. `0002-144662`  
   **User:** question: The average of fifteen results is 593 and that of the first fourteen is 594. The fifteenth result is? Options: (A) 575 (B) 602 (C) 579 (D) 586 (E) 592 answer: Stream of consciousness: 15 * 593 â€“ 14 * 594 = 579 The answer is …  
   **Assistant:** Stream of consciousness: Formula for area of an equilateral triangle is (side² * √3) / 4 Area = (16² * √3) / 4 Area = (256 * √3) / 4 Area = 64√3. The answer is (D).

7. `0001-190575`  
   **User:** If a desert garden's sprinkler system runs twice a day, watering the garden with four liters of water in the morning and six liters in the evening, how many days will it take for the system to use a total of 50 liters of water?  
   **Assistant:** The sprinkler system uses 4 liters of water in the morning and 6 liters in the evening, so it uses a total of 4 + 6 = 10 liters of water each day. If the system needs to use a total of 50 liters of water, it will take 50 / 10 = 5 days. …

8. `0002-221214`  
   **User:** A certain solution of alcohol and water is 5 percent alcohol. If 2.5 liters of alcohol and 7.5 liters of water are added to this solution, the solution produced is 9 percent alcohol. What is the initial volume of the solution?  
   **Assistant:** Let's denote the initial volume of the solution as V liters. Since the initial solution is 5% alcohol, the amount of alcohol in the initial solution is 0.05V liters. When 2.5 liters of alcohol and 7.5 liters of water are added, the total …

9. `0001-290973`  
   **User:** The Basque players , either for the Spanish or French teams , dominate international competitions . Basque players , playing for either the Spanish or the French teams , dominate international competitions . Are these two sentences …  
   **Assistant:** Yes, these two sentences are paraphrases of each other. They both say that Basque players, who play for either Spanish or French teams, are really good in international competitions. The sentences just use different words and structures, …

10. `0001-117539`  
   **User:** Create a list of european countries that are tax favorable (income tax) and detail their tax structure for tax residents. Explain the pros and cons of each destination, as well as, what are the forms and bureaucratic burden for each of …  
   **Assistant:** Here is a list of European countries that are known for their favorable income tax rates for tax residents, along with their tax structure, pros, cons, and bureaucratic requirements: 1. Bulgaria - Flat income tax rate of 10% - Pros: Low …
