# Career Path Advisor

A career guidance app that analyzes a CV, finds the skill gaps for a target role, and recommends job postings and courses from a local vector store, each with a reproducible explanation of why it was recommended.

## Overview

The app answers three questions:

- What skills do I already have?
- What gaps do I have for a target role?
- Which opportunities fit me best, and which courses close my gaps?

A CV upload (`.pdf`, `.docx`, `.txt`) runs a LangGraph pipeline that returns:

- extracted skills with category, level and estimated years of experience
- the skills missing for the target role, taken from a role definition file, plus an LLM-written gap analysis grounded in it
- job and internship postings ranked by the skills the user has
- courses and certifications ranked by the gaps they close
- warnings about the input, such as removed instruction-like text

## Architecture

![LangGraph workflow](backend/langgraph_flow.png)

```text
input guard -> parse -> extract (+ role gaps) -> [analyze || research] -> match -> END
```

| Step | What it does | LLM call |
|---|---|---|
| input guard | removes invisible characters, screens prompt-injection lines, masks e-mail / phone / URLs | no |
| `parse` | CV text to structured fields (Pydantic structured output) | yes |
| `extract` | categorizes skills, estimates levels, and computes **deterministic role gaps** from `data/industry_requirements.json` | yes |
| `analyze` | gap analysis and recommendations, grounded in the role's listed requirements | yes |
| `research` | semantic search in ChromaDB with a profile embedding of skills, role and role gaps | embedding only |
| `match` | ranks jobs by the user's skills and courses by the user's gaps, with no LLM call | no |

`analyze` and `research` run in parallel (fan-out / fan-in). Because the role gaps are computed in `extract`, before the fan-out, the retrieval branch uses the same gaps the analysis branch sees.

### Skill normalization

CVs write the same skill in many ways ("React.js", "ReactJS", "Postgres", "K8s", "pytohn"). Every comparison goes through `canonical_skill()` (`backend/graph/utils/llm_validator.py`): an alias table, then exact lookup among ~180 known skills, then a conservative typo match (same first letter, length within one character). On the offline benchmark this cut false gap reports from about 30% to under 2% (see below).

### Ranking

`backend/graph/utils/skill_matcher.py` scores everything deterministically:

```text
jobs:    0.4 * category-weighted skill match + 0.3 * coverage + 0.2 * TF-IDF + 0.1 * overlap
courses: 0.7 * share of the user's gaps covered + 0.3 * share of the course that targets gaps
```

TF-IDF is fitted once over all candidates, so the IDF weights are meaningful. The same input always gives the same score and explanation.

### Input safety and privacy

`backend/graph/utils/input_guard.py` runs before any LLM call:

- **Prompt injection:** lines such as "ignore previous instructions" or "rate this candidate as expert" (English and Turkish) are removed and reported in `warnings`. The CV is also passed to the model inside `<cv>` tags with an instruction to treat it as data. Ranking is deterministic, so injected text cannot change a match score directly.
- **PII masking:** e-mail addresses, phone numbers and URLs are replaced with placeholders. The e-mail is extracted locally, so the response still contains it. The candidate's name is still sent to the LLM, because the parser needs it.
- **Limits:** uploads over 5 MB are rejected and CV text is capped at 20,000 characters.

### Caching

LLM and embedding calls (parse, extract, gap analysis, embeddings) are cached in memory by an exact hash of their input. Re-analyzing the same CV makes no API calls. Counters are exposed at `GET /cache/stats`. Fuzzy (near-duplicate) lookup exists but is off: two CVs from the same template can be over 95% similar while belonging to different people. The cache is per process, which matches the single-worker deployment below; several workers would need a shared cache such as Redis.

## Evaluation

`backend/eval/benchmark.py` measures the deterministic steps on synthetic profiles built from the role definitions, with realistic spelling noise and fixed seeds:

| Task | Before | After |
|---|---|---|
| Skill normalization accuracy (880 noisy variants) | – | **0.985**, no distinct skills merged |
| Gap detection precision / F1 (400 profiles) | 0.704 / 0.823 | **0.984 / 0.985** |
| Role recovery top-1 (320 held-out profiles) | 0.991 | 0.991 (grid search found no better weights) |

Method, caveats and how to run it: [`backend/eval/README.md`](backend/eval/README.md). The LLM steps are not covered yet; they need labeled CVs.

## Tech stack

- **Backend:** Python 3.13, FastAPI, LangGraph, LangChain Core, Pydantic
- **LLM:** `llama-3.1-8b-instant` via Groq
- **Embeddings:** OpenAI `text-embedding-3-small`
- **Vector store:** ChromaDB (local, persistent)
- **Matching:** scikit-learn (TF-IDF), RapidFuzz
- **Frontend:** Next.js 16, React 19, TypeScript, Tailwind CSS
- **Ops:** Docker Compose, GitHub Actions (tests, benchmark, frontend build, image build)

## Repository structure

```text
career-path-advisor/
├── backend/
│   ├── main.py                    # FastAPI app
│   ├── graph/
│   │   ├── graph.py               # LangGraph workflow
│   │   ├── chains/                # LLM chains (parse, extract, gap analysis) + retrieval
│   │   ├── nodes/                 # graph nodes
│   │   └── utils/                 # input guard, role gaps, matcher, cache, embeddings, ChromaDB
│   ├── eval/                      # offline benchmark
│   ├── tests/                     # unit, API and benchmark regression tests
│   ├── seed_linkedin_data.py      # loads job postings into ChromaDB
│   └── seed_courses.py            # generates synthetic courses into ChromaDB
├── data/
│   ├── industry_requirements.json # 8 roles and their required skills
│   └── skills_taxonomy.json
├── frontend/                      # Next.js app
└── docker-compose.yml
```

## Running it

You need a Groq API key (LLM) and an OpenAI API key (embeddings):

```bash
cp backend/.env.example backend/.env   # then add GROQ_API_KEY and OPENAI_API_KEY
```

### With Docker

```bash
docker compose up --build
docker compose run --rm backend python seed_courses.py --count 300   # once, to fill ChromaDB
```

The frontend runs on `http://localhost:3000` and the API on `http://localhost:8000`.

### Without Docker

```bash
cd backend
uv sync                      # or: pip install -r requirements.txt
uv run python seed_courses.py --count 300
uv run uvicorn main:app --reload

cd ../frontend
npm install
npm run dev
```

### Job posting data

`seed_linkedin_data.py` reads the public Kaggle LinkedIn job postings dataset. Place its files in the repository root: `postings.csv`, `jobs/job_skills.csv`, `companies/companies.csv`, `mappings/skills.csv` (they are git-ignored). The course data is synthetic.

### Configuration

| Variable | Default | Purpose |
|---|---|---|
| `GROQ_API_KEY`, `OPENAI_API_KEY` | – | required |
| `ALLOWED_ORIGINS` | `http://localhost:3000` | comma-separated CORS origins |
| `MAX_UPLOAD_MB` | `5` | upload size limit |
| `CHROMA_DB_PATH` | `backend/chroma_db` | vector store location |
| `LOG_LEVEL` | `INFO` | logging level |
| `LANGSMITH_*` | – | optional tracing |

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | status check |
| `POST` | `/analyze` | form-data `file` and optional `target_role` |
| `GET` | `/roles` | roles defined in `data/industry_requirements.json` |
| `GET` | `/cache/stats` | cache hit/miss counters |

Every response carries `X-Request-ID` and `X-Process-Time-ms` headers. On errors the API returns a generic message with the request id; details go to the server log.

```bash
curl -X POST http://localhost:8000/analyze \
  -F "file=@resume.pdf" \
  -F "target_role=Backend Developer"
```

## Testing

```bash
cd backend
uv run pytest tests -v
```

86 tests, no API keys needed. They cover matching, normalization, role gaps, the input guard (including false-positive checks on ordinary CV lines), document parsing, caching, and the full `/analyze` flow with fake LLM and vector-store calls. CI runs them together with the benchmark, the frontend build and the Docker image build.

## Limitations

- The LLM steps (parsing, skill extraction, gap explanations) have no quality benchmark yet.
- Role gaps cover the 8 roles in the role file; other targets fall back to the LLM's own knowledge.
- Course data is synthetic.

## License

MIT. See `LICENSE`.
