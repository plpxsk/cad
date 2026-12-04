# TODO

- [ ] Hybrid search for the agent: BM25 + embeddings with rank fusion. Plan: [docs/plans/search.md](docs/plans/search.md)
- [ ] Agent answers about categories that aren't columns (e.g. roleplay): state the definition, check results. Plan: [docs/plans/categories.md](docs/plans/categories.md)
- [ ] Tool-call limit can be exceeded: `cad/agent.py` checks `MAX_TOOL_CALLS` only after a whole batch of parallel calls, so the agent can make 7–8 calls while the docs say at most 6. Fix the check or the docs.
