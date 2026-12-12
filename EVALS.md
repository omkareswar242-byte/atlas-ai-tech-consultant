# ATLAS evaluation

GitHub Actions run [48746292323](https://github.com/omkareswar242-byte/atlas-ai-tech-consultant/actions/runs/48746292323) executed 14 regression tests and 74 fixed evaluation cases per retrieval configuration. The run also recorded the real browser walkthrough and fetched ten Brilliant Directories articles. The raw records are in [evals/results](evals/results).

## Quality and latency

Each cell gives passed cases and p50 / p95 request latency in milliseconds. These timings include the local API and storage, with a warm index for most requests.

| Configuration | Knowledge | Inbox | Scope |
| --- | --- | --- | --- |
| TF-IDF | 23/26 · 6.4 / 8.5 | 20/20 · 10.1 / 10.3 | 28/28 · 14.5 / 20.8 |
| Latent semantic analysis | 25/26 · 6.5 / 7.6 | 20/20 · 10.1 / 10.6 | 28/28 · 14.4 / 21.0 |
| Hybrid (default) | 25/26 · 5.8 / 7.6 | 20/20 · 10.1 / 10.6 | 28/28 · 14.1 / 20.6 |

The knowledge grader checks the source, key answer text and screenshot link where applicable. Unanswerable cases pass when the workflow creates an escalation. Inbox cases check the expected category, review requirement and a nonempty reply. The scope grader checks an expected requirement, source passages, ordered effort ranges and the approval gate on export. Passing a case does not establish full proposal quality or the real-world accuracy of its effort estimate.

The candidate configurations used the same seed corpus, questions and local generation. Each incurred $0 in model API charges. The default tied LSA on this sample. Its combination of semantic and lexical scores preserves explicit matches to labels and IDs. Small timing differences are descriptive and may vary with runner load.

## Failures and reliability

KB-024 asks whether the member search URL can route people into a private CRM. All three configurations retrieved a related settings passage instead of escalating. The lexical configuration also missed the expected favicon and invoice answers (KB-003 and KB-016). Keyword overlap is an incomplete test of whether a passage answers the entire question. The risk is visible in the raw output. Claude mode adds a separate sufficiency check which has yet to be measured.

All 14 regression tests passed. They cover duplicate approval, the 20-approval threshold, a shorter drafting style after reviewer feedback, exact-question expert resolution, approval of scope revisions, persistence of the approved baseline, and ingestion update and removal with a controlled sitemap. The live trial added ten articles without failures. Full-corpus performance and removal detection on the live site remain unmeasured. The trial ran without Claude vision.

## Reproduce

```bash
python -m pytest -q
python -m evals.run_evals --retrieval tfidf
python -m evals.run_evals --retrieval lsa
python -m evals.run_evals --retrieval hybrid
python -m scripts.crawl_probe
```

For a paid comparison, choose two available Claude model IDs, configure the funded API key locally, and run the same command with `--model MODEL_ID --input-usd INPUT_RATE --output-usd OUTPUT_RATE`. Rates are per million tokens. The runner records input and output tokens, successful calls, retry counts, latency and failures. Compare with the same corpus and retrieval configuration. Validate qualitative outputs against independent reviewer judgments. Live Claude quality, latency, and cost are pending a funded run. The published results compare local retrieval configurations.
