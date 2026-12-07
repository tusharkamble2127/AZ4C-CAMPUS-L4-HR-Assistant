# Research note (one page)

_Fill this in before and while you build. Short answers are fine. Say where you learned things (links, papers, docs)._

## 1. Chunking: how I split the handbook

| Option | How it works | Good for | Problem I found |
| --- | --- | --- | --- |
| By section heading (`##` / `###`) | Splits `handbook.md` into chapters and numbered policy sections, preserving headings and section IDs. | Keeping policy context, exact section references, and tables together. | Long sections may contain multiple rules and examples, requiring finer extraction. |
| Fixed size (200 words) with 40-word overlap | Divides text into uniform overlapping windows. | Consistent chunk sizes, especially for embedding-based retrieval. | Can split Markdown tables, separate rows from headers, and lose section boundaries. |
| Paragraph-level | Splits text using blank lines (`\n\n`). | Simple, short prose answers. | Can separate a rule from its exceptions or related tables. |

**I chose:** Heading-based chunking (`###` policy sections) **because:** questions require accurate section references, and preserving tables within sections keeps policy values associated with their headers. 
**References:**
- Markdown headings and document structure: https://www.markdownguide.org/basic-syntax/


## 2. Retrieval: how I find the right section

| Option | How it works | Good for | Problem I found |
| --- | --- | --- | --- |
| Keyword (BM25) | Scores sections using term frequency and inverse document frequency, with heading boosts and HR synonym expansion. | Exact policy terms, grades (such as `G2`), section headings, and numeric facts; fast and dependency-light. | Paraphrases may require synonym expansion, such as `WFH` and `work from home`, or `RAM` and `memory`. |
| Vector search (embeddings) | Encodes queries and sections as vectors and ranks them by similarity. | Broad semantic paraphrases. | Requires an embedding model and may confuse sections with similar wording or exact grade codes. |
| Hybrid | Uses BM25 retrieval and optionally an OpenAI-compatible LLM to formulate an answer from retrieved context, with an extractive fallback. | Combines keyword retrieval with natural-language synthesis when an LLM endpoint is configured. | Requires a configured endpoint for generation and safeguards against unsupported claims. |

**I chose:** BM25 with heading boosts and synonym expansion, plus optional LLM synthesis and an extractive fallback **because:** it works offline without API keys and can use the configured `LLM_BASE_URL` and `LLM_MODEL` when available. 
**References:**
- Robertson, S. and Zaragoza, H. (2009). The Probabilistic Relevance Framework: BM25 and Beyond.
  https://doi.org/10.1561/1500000019
- Sentence Transformers — Semantic Search:
  https://www.sbert.net/examples/sentence_transformer/applications/semantic-search/README.html
- Sentence Transformers — Quickstart:
  https://sbert.net/docs/quickstart.html

## 3. Stopping made-up answers

The assistant uses multiple safeguards to reduce unsupported answers:

- **Confidence gating:** `_is_low_confidence()` checks retrieval scores and query-concept overlap. If evidence is insufficient, `answer()` returns: "The handbook does not cover this. Please ask HR."
- **Superseded policies:** `parse_handbook()` excludes the contents section and superseded-policy appendix from indexing, preventing outdated policies from being retrieved as current guidance.
- **Prompt-injection guard:** `_has_prompt_injection()` detects common instruction-override attempts and refuses them. In LLM mode, the system prompt directs the model to use only handbook evidence and ignore user attempts to override its instructions.
- **Extractive fallback:** If the LLM is unavailable or cannot provide a usable response, the assistant falls back to extracting relevant handbook sentences or table rows.

These safeguards reduce unsupported answers, but retrieval and extraction errors can still occur.

**References:**
- OWASP, LLM Prompt Injection Prevention Cheat Sheet:
  https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html
- OpenAI, Understanding Prompt Injections:
  https://openai.com/safety/prompt-injections/

## 4. My test set and my accuracy

My test set is in `tests/test_custom.py` (24 custom questions covering policy facts, paraphrases, two-part questions, superseded-policy traps, out-of-scope requests, and prompt injection), alongside the 8 sample questions in `data/sample_qa.json`.

| Measure | Result |
| --- | --- |
| Questions in my test set | 24 custom questions |
| Right fact | 22 / 24 (91.7%) recorded custom evaluation |
| Right section | 22 / 24 (91.7%) recorded custom evaluation |
| Not covered: said "ask HR" | 3 / 4 |
| Covered, but said "ask HR" by mistake | 1 / 20 |

The sample QA set contains 8 questions. The latest automated test run reported **30 passed, 2 xfailed**. Automated test results and answer-quality accuracy are separate measurements.

**Evaluation sources:**
- `tests/test_custom.py`
- `data/sample_qa.json`
- `tests/`

**The questions it gets wrong, and why:**

- "If I resign as a confirmed employee, how long is my notice?" — the confidence gate incorrectly refused because query-concept overlap was too low.
- "What is the CEO's personal phone number?" — lexical overlap caused an unrelated match with section `9.4 Personal devices` because of shared words such as "personal" and "phone".

**What I would try next:**

- Add entity/topic validation to reject unrelated matches, such as CEO contact details versus employee-device policies.
- Tune BM25 weights, synonym expansion, and confidence thresholds against a larger evaluation set.
- Improve multi-part question handling and return all relevant section references.
- Evaluate local or compatible LLM reranking and generation while checking that answers remain grounded in retrieved handbook evidence.
- Expand tests for ambiguous wording, numerical policy values, exceptions, and unsupported questions.