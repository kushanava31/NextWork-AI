# Phase 4 evaluation

Phase 13 reran the ranking, warning and retrieval benchmarks and added labelled extraction, application and runtime cases. [Phase 13 report](../docs/phase13-evaluation.md) · [Fixtures](phase13_cases.json) · [Recorded measurements](phase13_results.json)

`phase4_internships.json` contains 24 synthetic English-language internship descriptions representative of India-facing backend, data, ML, frontend, cloud, and related roles, plus four labelled candidate profiles. The data includes a US-only position, a mismatched graduation cohort, Indian city settings, and India-eligible remote roles. The pair grades were authored for evaluation. This directory is separate from the application package and production catalogue.

Grades are 0 for irrelevant or ineligible, 1 for adjacent, 2 for strong fit, and 3 for priority. A grade of at least 2 counts as relevant for binary metrics. No weights were fitted to these labels. TF-IDF computes corpus statistics on opportunity text at inference time without access to relevance labels.

- **Precision@5 and Precision@10** measure the number of relevant listings returned in the first five or ten positions, divided by that position limit.
- **Recall@10** measures the fraction of all relevant listings that reached the first ten positions.
- **NDCG@10** scores graded relevance by position using `(2^grade - 1) / log2(position + 1)`, then divides by the score of the ideal ordering. Positions start at one.
- **Latency** measures the warm end-to-end ranking call, including eligibility, vectorization or embeddings, and explanations. Database access, network downloads, and model loading are excluded. Model load time from the local cache is reported separately.
- **Memory** is the peak process RSS for each isolated run, including libraries and any loaded model. RSS does not capture a separate breakdown of Metal-managed allocations.

Results average over four profiles. Each method performs one warm-up and five timed requests per profile, for 20 timed requests. Hybrid timings recompute opportunity embeddings, so the benchmark shows the cost before any pgvector cache hits.

## Measured results

Apple M5 with 16 GB of RAM, macOS 26.6 ARM64.

| Method | P@5 | P@10 | R@10 | NDCG@10 | Median ms | P95 ms | Peak RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| keyword | 0.950 | 0.525 | 1.000 | 0.948 | 0.87 | 1.02 | 45.56 |
| tfidf | 0.900 | 0.525 | 1.000 | 0.967 | 1.91 | 2.38 | 121.52 |
| hybrid (cpu) | 1.000 | 0.525 | 1.000 | 0.990 | 52.91 | 56.41 | 502.48 |
| hybrid (mps) | 1.000 | 0.525 | 1.000 | 0.990 | 33.06 | 35.48 | 422.17 |

Hybrid CPU and MPS produced identical top-10 orderings for the four profiles. The highest NDCG came from hybrid matching. The baselines had lower latency and peak memory, and all methods reached every grade-2-or-higher listing within the first ten results on this fixture.

## Reproduce

Install the optional model dependencies and run each method as a new process. On the first hybrid run, omit `--local-files-only` to download the pinned weights.

```sh
uv sync --locked --extra semantic
export HF_HUB_OFFLINE=1 OMP_NUM_THREADS=4 VECLIB_MAXIMUM_THREADS=4 TOKENIZERS_PARALLELISM=false
uv run --locked --extra semantic python -m nextmove_ai.recommendations.evaluate evaluation/phase4_internships.json --method keyword
uv run --locked --extra semantic python -m nextmove_ai.recommendations.evaluate evaluation/phase4_internships.json --method tfidf
uv run --locked --extra semantic python -m nextmove_ai.recommendations.evaluate evaluation/phase4_internships.json --method hybrid --device cpu --local-files-only
uv run --locked --extra semantic python -m nextmove_ai.recommendations.evaluate evaluation/phase4_internships.json --method hybrid --device mps --local-files-only
```

If the model is absent from the local cache, also omit `HF_HUB_OFFLINE` for the first hybrid run.

[Recorded results](phase4_results.json) include the corpus digest, versions, latency, RSS, and per-profile ranked IDs. This small authored dataset tests representative phrases and basic eligibility cases. It provides limited evidence about ranking on natural listings, broader career backgrounds, and other languages.

## Phase 5 trust evaluation

The Phase 4 ranking numbers above are the original Phase 4 results. The current ranker uses Phase 5 quality evidence.

`phase5_listings.json` contains 26 synthetic examples with manually assigned warning and completeness labels. It includes ordinary postings, incomplete records, expired listings, and cases with misleading wording, payment demands, or unexpected destinations. Live probe observations in the dataset are synthetic. The fixture file is evaluation-only.

```sh
uv run --locked python -m nextmove_ai.trust.evaluate evaluation/phase5_listings.json
```

A suspicious warning is a warning from an identity, destination, payment, compensation, or misleading-role rule. Unknowns and follow-up requests do not count as positive predictions. Closed and stale signals are tracked separately. A quality gap means at least one applicable completeness check was unconfirmed.

| Target | True positives | True negatives | False positives | False negatives |
| --- | ---: | ---: | ---: | ---: |
| Suspicious warning | 8 | 16 | 1 | 1 |
| Quality gap | 6 | 20 | 0 | 0 |

Suspicious warning precision and recall were both **88.9%**. The false-positive rate was **5.9%** and the false-negative rate was **11.1%**. The false positive quoted a fee request in an anti-fraud notice. The rules missed a request to send a gift voucher before receiving a joining letter. Coverage on this small authored dataset gives no estimate of performance on the wider internship market. See the [per-listing results](phase5_results.json).

## Phase 6 retrieval and grounding evaluation

Six evaluation-only queries use hand-labelled target opportunities from the local 8 December 2026 public catalogue. Other returned opportunities are unjudged. Measures use the first five distinct opportunity IDs. Hit@5 asks whether any known target appeared. Recall measures the proportion of known targets retrieved, and MRR uses the reciprocal rank of the first known target. These metrics cover the curated queries and partial labels.

| Method | Hit@5 | Recall of known targets @5 | MRR@5 | Answers citing a known target | Verbatim facts |
| --- | ---: | ---: | ---: | ---: | ---: |
| Keyword | 5/6 | 0.750 | 0.833 | 4/6 | 16/16 |
| Semantic | 6/6 | 1.000 | 1.000 | 6/6 | 16/16 |
| Hybrid | 6/6 | 0.917 | 1.000 | 6/6 | 16/16 |

The answer evaluation used the local extractive composer. The quote check verifies that each fact is a literal span in its cited passage. It leaves finer judgments about meaning and answer completeness open. Regression tests cover unsupported quotes, invented citations, advice with unresolved citations, abstention, and mocked provider failures. Live LLM answer quality is unevaluated.

To reproduce against the same retained catalogue:

```sh
uv run --locked --extra semantic --env-file .env nextmove grow index --semantic
uv run --locked --extra semantic --env-file .env python -m nextmove_ai.growth.evaluate evaluation/phase6_queries.json
```

The evaluation reports when a target is absent in a refreshed catalogue. [Per-query results](phase6_results.json)

## Phase 16 career agent

Compare four bounded local or scripted approaches on 110 labelled synthetic tasks, using real PostgreSQL and MCP service calls. The files cover expected intent, tool sets, safe failure and selected search arguments. Hosted evaluation requires a separate opt-in, an approved server credential and explicit caps. [Validation and reproduction](../docs/phase16-agent-validation.md) · [Tasks](phase16-tasks.json) · [Measured benchmark](agent-benchmark.json) · [Model usage report](agent-cost-report.json)

## Phase 17 recommendation and extraction evaluation

The versioned generator creates 50 synthetic profiles and 500 synthetic opportunities. Ranking, extraction and trust evaluation use no participant data. [Dataset methodology and reproduction](../docs/phase17-career-intelligence.md) · [Ranking](phase17-ranking-results.json) · [Extraction](phase17-profile-results.json) · [Trust](phase17-trust-results.json)
