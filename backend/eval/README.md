# Offline benchmark

`eval/benchmark.py` measures the deterministic parts of the pipeline (skill normalization, gap detection and ranking weights) with no API key and no external data.

```bash
cd backend
uv run python -m eval.benchmark      # prints the table below, writes eval/results.json
```

## Method

Profiles are **synthetic**. Each is built from one of the 8 roles in `data/industry_requirements.json`: it gets 30–80% of the role's required skills plus 1–4 unrelated skills. Every skill is then written the way a CV might write it: in a different case, as an alias ("Postgres", "K8s"), with a suffix ("React.js"), with extra spacing or a trailing period, and in 15% of cases with a one-character typo. Seeds are fixed, so the results are reproducible.

## Results

| Task | Metric | Before | After |
|---|---|---|---|
| Skill normalization (880 noisy variants of 176 skills) | accuracy | – | **0.985** |
| | distinct skills wrongly merged | – | **0** |
| Gap detection (400 profiles) | precision | 0.704 | **0.984** |
| | recall | 0.991 | 0.986 |
| | F1 | 0.823 | **0.985** |
| Role recovery (320 held-out profiles) | top-1 / MRR, default weights | – | 0.991 / 0.995 |
| | top-1 / MRR, grid-searched weights | – | 0.991 / 0.995 |

"Before" is the previous matching: lowercase, then exact string comparison. It reported a skill such as PostgreSQL as missing when the CV said "Postgres", so about 30% of the gaps it reported were false.

## Caveats

- The alias variants come from the same alias table the normalizer uses, so for that kind of noise the score is an upper bound. Case, spacing, suffix and typo noise do not depend on the table.
- Role recovery is saturated: with 8 well-separated roles, the default weights are already near the ceiling and a grid search on the train split does not improve the test split. The weights were therefore left unchanged. Tuning them properly needs labeled data, such as which recommendations users opened or applied to.
- None of this measures the LLM steps (CV parsing, skill extraction, gap explanations). Those need labeled CVs and API calls.

`tests/test_benchmark.py` runs a smaller version on every CI build and fails if normalization accuracy drops below 0.95 or gap-detection F1 below 0.95.
