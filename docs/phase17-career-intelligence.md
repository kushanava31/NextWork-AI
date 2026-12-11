# Phase 17 career intelligence

Phase 17 adds a versioned taxonomy for 15 domains, sentence-level requirement signals, a PostgreSQL-backed evidence projection, personal feedback, market distributions and richer project suggestions. Recommendations still use deterministic eligibility. The structured evidence ranker gives users an inspectable second view of fit and keeps the application scope separate from ranking. [Taxonomy](skill-taxonomy.md) · [Model card](recommendation-model-card.md)

## Data and provenance

The [dataset generator](../evaluation/phase17_dataset.py) creates 50 artificial candidate profiles and 500 artificial opportunities across 10 Indian technology tracks and five locations. Candidates vary in degree, graduation year and experience. Posting data varies by geography, stage, graduation condition, wording and technology. There are 25,000 grade assignments defined by case metadata and the authored relevance rubric. Template families share wording, so the dataset measures controlled behavior. It contains no real participant records, licensed listings, recruiter judgements or hiring outcomes. The previous four-profile fixture was rerun separately. No phase dataset was used to fit a model.

For independent evaluation, recruit consenting reviewers, show profile and listing evidence in randomized order, withhold method names and labels, independently score a common subset twice and adjudicate disagreements. Use grades 0–3 from irrelevant to strongly relevant, with separate eligibility findings. Keep private data and provider permissions outside the repository. The ranking runner accepts a JSON object mapping profile labels to complete listing-grade objects via `--annotations` and records its SHA-256. It does not verify the caller's independence. Obtain and record the review process and permissions before publishing those results.

The synthetic extraction run covers resume, research, project, user-entered, job and repository context examples. It compares token dictionaries, a boundary-aware phrase recognizer, and contextual entity rules. Local MiniLM normalization is a separate open-set experiment with minimum similarity and top-two margin. It has no effect on accepted production skills. An independently labelled comparison with a trained NER system and a supported multilingual corpus remains outstanding. An LLM would need to demonstrate precision and traceable evidence gains before adoption.

The [trust runner](../evaluation/phase17_trust.py) extends the previous 26 examples with 34 synthetic fixtures. Evidence excerpts support specific warnings. Availability and content completeness are checked separately from risk. No probes are live. The rules recognize payments in kind in explicit recruitment contexts and distinguish quoted fraud examples and optional fees from applicant payment requests.

## Evidence graph and market scope

The graph is a bounded projection of PostgreSQL profile, skill, project and document records through their foreign keys. Accepted evidence retains its source type, document/page/line references and URL where present. Skills connect to curated aliases, prerequisites and career domains. An optional role query projects source-backed opportunity requirements and projects that address named gaps. Company, role, certificate and assessment context remains in existing relational services and evidence kinds. There is no general graph traversal engine or dedicated graph database. The ranking benchmark includes an ablation without reviewed project excerpts. It does not establish value for a new graph database.

Market statistics count each canonically stored posting once per skill or pair. Geography uses the primary identified Indian location, with a country fallback. Compensation bands use disclosed INR minima and separate monthly and annual observations. Duration groups explicitly stated internship durations with weeks and months kept separate. Academic evidence records stated qualifications or graduation windows. Observation-month rows group last-seen dates. Skill share changes compare the two latest first-seen months with sufficient observations in the visible sample. Historical snapshots would be required to estimate broader changes in underlying demand. The UI reports the field-level missing share and suppresses distribution buckets below the known-value minimum. The underlying role sample is limited to permitted stored descriptions. It cannot support nationwide claims.

Projects use greedy coverage of distinct gaps, preferring ideas that address several skills. Gap weights are twice the count of required postings plus the count of preferred postings. Each result carries the sampled role, supporting listing evidence, prerequisites, milestones and criteria for evaluating a portfolio artifact.

## Feedback and API

Migration `0013` adds private feedback with the account ID, target kind, target ID, provenance and timestamps. The user can save a listing, hide it from personalized recommendations, explain an unsuitable result, report a missing requirement, indicate novelty, rate a suggested project and voluntarily record an application outcome. Profile corrections still use the existing document review workflow. Records can be removed, are included in account export, and follow account deletion. Saving a role has no effect on application status. Exports and model evaluations stay separate from pooled training data. Existing device bookmarks remain readable in the browser, and new bookmarks are kept on the account.

| Route | Function |
| --- | --- |
| `GET /v1/career/evidence?role=Backend+Engineer` | Read owned evidence edges and optional source-backed role relationships |
| `GET /v1/recommendations?method=evidence&opportunity_id=<uuid>` | Evaluate a single listing, including scores and exclusions |
| `GET /v1/career/saved` | Page through owned bookmarks with currently visible sources |
| `GET/PATCH/DELETE /v1/career/feedback/{kind}/{target}` | Manage owned listing, project or application feedback |

## Measured results

| Method | Precision@5 | Precision@10 | Recall@10 | NDCG@10 | Median / p95 | Peak RSS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| keyword | 0.756 | 0.400 | 1.000 | 0.956 | 85.4 / 157.3 ms | 55.6 MiB |
| tfidf | 0.760 | 0.400 | 1.000 | 0.968 | 46.8 / 76.7 ms | 131.5 MiB |
| semantic | 0.760 | 0.400 | 1.000 | 0.977 | 81.2 / 375.6 ms | 467.4 MiB |
| hybrid | 0.760 | 0.400 | 1.000 | 0.978 | 108.5 / 532.5 ms | 483.3 MiB |
| evidence | 0.760 | 0.400 | 1.000 | 0.963 | 72.6 / 89.5 ms | 55.8 MiB |

Every method retrieved all labelled relevant listings within the top ten on this synthetic fixture. Each candidate had fewer than ten relevant postings, which limits Precision@10. No returned posting violated the fixture checks for known stage, city or graduation year. The hybrid gain over keyword was about 0.023 NDCG points. The high memory demand and the lack of independent judgements support keeping the existing default.

Removing project excerpts from the structured evidence heuristic produced the same NDCG@10 in this run. The fixture projects largely overlap with candidates’ stated practice domains, so the ablation cannot establish whether richer or more diverse project evidence improves rankings.

The synthetic extraction benchmark measured 87.5% precision and 70% recall for token lookup, 93.0% precision and 100% recall for boundary phrase recognition, and 100% precision and recall for contextual rules on 26 examples. These are in-fixture measurements. MiniLM alias normalization matched 8 of 10 expected outcomes and remains experimental.

The trust benchmark measured 60 labelled synthetic listings. Risk checks returned 25 true positives and 35 true negatives, with 0 false positives and 0 false negatives. Both explicitly unavailable cases produced availability warnings. The fixture patterns informed the rules, so this measurement is unsuitable as a production fraud estimate.

## Reproduce

Use the existing cached model revision and an isolated backend test database. Each rank method starts in a fresh process. Latency includes ranking, eligibility and per-query encoding where applicable, with listing vectors cached across queries. It excludes model loading and network round trips.

```sh
uv sync --locked --extra api --extra semantic
for method in keyword tfidf semantic hybrid evidence; do
  OMP_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false \
    .venv/bin/python evaluation/phase17_ranking.py "$method"
done
.venv/bin/python evaluation/phase17_ranking.py evidence --without-projects
.venv/bin/python evaluation/phase17_profile.py
.venv/bin/python evaluation/phase17_trust.py
uv run --locked pytest
```

Precision@k uses k as its denominator and counts labels of 2–3 as relevant. Recall@10 divides returned relevant items by all relevant items per candidate. NDCG@10 applies grade gain `2^grade − 1` with logarithmic position discount and divides by the ideal discounted gain. MRR@10 uses the reciprocal position of the first relevant result. Coverage is the share of catalogue IDs recommended at least once. Diversity uses distinct employer IDs divided by returned listings. Eligibility error means a returned fixture contradicts the independent scenario fields for stage, city or year. Tail timings and peak process RSS depend on the host and initialized libraries.

See [ranking results](../evaluation/phase17-ranking-results.json), [profile extraction results](../evaluation/phase17-profile-results.json) and [trust results](../evaluation/phase17-trust-results.json).

## Verification

The full backend suite passed 240 tests against PostgreSQL and Redis. The final focused rerun passed 82 tests. Ruff, frontend lint and TypeScript checks passed, with 4 Vitest tests passing. The isolated ARM64 Docker stack ran migration `0013` and passed the API and web health checks. Playwright reported 7 passed and 1 skipped. The skipped test requires the separate scripted-reasoner fixture. The browser verified persisted feedback, signed-in bookmarks, opportunity explanations and market distributions on a synthetic approved source.
