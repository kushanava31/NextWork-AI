# NextWork recommendation model card

| Field | Value |
| --- | --- |
| System | NextWork opportunity recommendation |
| Feature schema | Phase 17 v1 |
| Production default | Keyword coverage with deterministic eligibility |
| Available comparisons | Keyword, TF-IDF, MiniLM semantic, weighted hybrid, structured evidence heuristic |
| Pretrained encoder | Existing revision-pinned `all-MiniLM-L6-v2` through local Sentence Transformers |
| Training configuration | No NextWork model training. Existing hybrid and evidence weights are hand-set. |
| Datasets | Phase 4 synthetic fixture and Phase 17 synthetic generator v2. SHA-256 fingerprints and per-slice results are in the evaluation artifact. |
| Intended use | Help users compare opportunities using reviewed capabilities, eligibility and observed source data |
| Interpretation | Scores are relevance summaries. Interview selection, hiring outcomes and proficiency require separate evidence. |

## Feature definitions

Hard checks evaluate established country and work authorization, explicit academic qualifications and year, experience and stated location, employment and stipend constraints. Explicit failures are excluded. Unknown requirements remain visible and strict mode can exclude them. Missing candidate evidence contributes no claim of capability.

- **Keyword:** Count canonical required skills with reviewed support and divide by the number identified. An empty required skill set is flagged as unknown.
- **TF-IDF:** Token and bigram counts receive logarithmic term frequency and inverse document frequency. Cosine is the dot product divided by the product of vector lengths. Vocabulary and document frequencies come from the eligible corpus for that request. [Scikit-learn feature extraction](https://scikit-learn.org/stable/modules/feature_extraction.html)
- **Semantic:** MiniLM encodes candidate and listing text as normalized vectors. Cosine measures orientation. The system clips negative similarity to zero and bounds text length. This can detect lexical variation but it can also conflate related, distinct capabilities. [MiniLM model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)
- **Existing hybrid:** Sum 35% required coverage, 25% semantic similarity, 15% project-supported coverage, 15% preference alignment and 10% listing completeness. Preference alignment uses observable preference checks and role overlap. Missing and unknown evidence are surfaced in the output.
- **Structured evidence:** Use required skill coverage (50%), preferred skill coverage (15%), reviewed project-supported required skill coverage (20%) and title/target-role Jaccard overlap (15%). If a feature is undefined because the listing or profile supplies no corresponding input, divide the remaining weights by their sum. No amount of similarity overrides a failed eligibility check. The experimental method is available in listing details. The general ranking default remains keyword while the evaluation evidence is synthetic.

Opportunity freshness and quality remain separate explanation signals. A saved opportunity is a bookmark, and a rejection is a voluntary outcome rather than a skill judgement. Explicitly irrelevant feedback hides that opportunity from the same account's recommendation list. Save activity, application outcomes and project ratings are not training data.

## Lifecycle and rollback

Reproduce independent processes using the commands in the [Phase 17 report](phase17-career-intelligence.md). Preserve the exact repository revision, dataset hash, feature schema, method name, optional validated `Weights` JSON, encoder revision and metrics together. These are JSON artifacts for deterministic configurations. No fitted binary model is serialized. The existing pgvector cache keys include the encoder identity and text fingerprint. Reverting to `method=keyword` keeps profile, feedback and cache data compatible.

Track quality per role and experience slice, plus explicit eligibility failures, abstention, latency and memory. A published benchmark checks these locally. Continuous production performance monitoring and independently adjudicated feedback require an operator and consented evaluation data.

A first supervised experiment would compare logistic regression over interpretable normalized features and a small pairwise or gradient-boosted model if there are enough independent judgements. Pairwise rankers learn ordering within a candidate's eligible slate, while pointwise logistic regression assigns a relevance label to each pair. A grouped split must keep each person and near-copy employer/role listing family on one side. Freeze an untouched time-based holdout and promote a method only if it improves relevant cohorts without increasing eligibility errors. LightGBM and XGBoost are possible research options, with no runtime dependency introduced. [LightGBM ranking reference](https://lightgbm.readthedocs.io/en/stable/pythonapi/lightgbm.LGBMRanker.html)
