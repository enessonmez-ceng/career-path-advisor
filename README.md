# Career Path Advisor

A career guidance app that analyzes a CV, extracts and categorizes skills, finds the gaps for a target role, and recommends job postings and courses from a local vector store.

## Overview

The app answers three questions:

- What skills do I already have?
- What gaps do I have for a target role?
- Which opportunities fit me best?

A CV upload runs a LangGraph pipeline that returns:

- extracted skills with category, level and estimated years of experience
- gap analysis, strengths and areas to improve for the target role
- ranked recommendations, each with a match score and a deterministic explanation

## Architecture

![LangGraph workflow](backend/langgraph_flow.png)

```text
parse -> extract -> [analyze || research] -> match -> END
```

| Node | What it does | LLM call |
|---|---|---|
| `parse` | CV text to structured fields (Pydantic structured output) | yes |
| `extract` | categorizes skills and estimates level / years | yes |
| `analyze` | gap analysis against the target role | yes |
| `research` | semantic search over ChromaDB (profile embedding vs. opportunity embeddings) | embedding only |
| `match` | re-ranks results with a deterministic hybrid score | no |

`analyze` and `research` run in parallel (fan-out / fan-in); `match` waits for both. Because of this, `research` does not yet see the gaps computed by `analyze`: the profile embedding uses skills and target role only.

### Matching

`match` scores every opportunity without an LLM call (`backend/graph/utils/skill_matcher.py`):

```text
score = 0.4 * category-weighted skill match
      + 0.3 * skill coverage
      + 0.2 * TF-IDF similarity (when text is available)
      + 0.1 * overlap coefficient
```

The same input always gives the same score and explanation.

### Caching

LLM and embedding calls are cached in memory by an exact hash of their input (`backend/graph/utils/cache_service.py`), so re-analyzing the same CV skips the parse, extract and embedding calls. Counters are exposed at `GET /cache/stats`.

The cache also supports fuzzy (near-duplicate) lookup, but the pipeline does not use it: two CVs from the same template can be over 95% similar while belonging to different people, and a fuzzy hit would return one person's details to another.

## Tech stack

- **Backend:** Python 3.13, FastAPI, LangGraph, LangChain, Pydantic
- **LLM:** `llama-3.1-8b-instant` via Groq
- **Embeddings:** OpenAI `text-embedding-3-small`
- **Vector store:** ChromaDB (local, persistent)
- **Matching:** scikit-learn (TF-IDF), RapidFuzz
- **Frontend:** Next.js 16, React 19, TypeScript, Tailwind CSS

## Repository structure

```text
career-path-advisor/
├── backend/
│   ├── main.py                    # FastAPI app
│   ├── graph/
│   │   ├── graph.py               # LangGraph workflow
│   │   ├── state.py
│   │   ├── chains/                # LLM chains (parse, extract, gap analysis) + retrieval
│   │   ├── nodes/                 # graph nodes
│   │   └── utils/                 # matcher, cache, embeddings, ChromaDB, validator
│   ├── tests/test_core.py
│   ├── seed_linkedin_data.py      # loads job postings into ChromaDB
│   └── seed_courses.py            # generates synthetic courses into ChromaDB
├── data/
│   ├── industry_requirements.json # roles and their required skills
│   └── skills_taxonomy.json
└── frontend/                      # Next.js app
```

## Local development

### Prerequisites

- Python 3.13+ and [uv](https://docs.astral.sh/uv/) (or pip)
- Node.js 18+
- a Groq API key (LLM) and an OpenAI API key (embeddings)

### Backend

```bash
cd backend
uv sync                      # or: pip install -r requirements.txt
cp .env.example .env         # then add GROQ_API_KEY and OPENAI_API_KEY
uv run uvicorn main:app --reload
```

The API runs on `http://localhost:8000`.

### Seeding the vector store

Recommendations come from ChromaDB, so seed it once before the first run:

```bash
cd backend
uv run python seed_courses.py --count 300
uv run python seed_linkedin_data.py --sample 2000
```

`seed_linkedin_data.py` reads the public Kaggle LinkedIn job postings dataset. Place its files in the repository root: `postings.csv`, `jobs/job_skills.csv`, `companies/companies.csv`, `mappings/skills.csv` (they are git-ignored). The course data is synthetic.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

The frontend runs on `http://localhost:3000`; set `NEXT_PUBLIC_API_URL` if the API is elsewhere.

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | status check |
| `POST` | `/analyze` | form-data `file` (`.pdf`, `.docx`, `.txt`) and optional `target_role` |
| `GET` | `/roles` | roles defined in `data/industry_requirements.json` |
| `GET` | `/cache/stats` | cache hit/miss counters |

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

The tests need no API keys. They cover match scoring, skill validation, caching (including the exact-match default) and ranking, and run on every push and pull request in GitHub Actions.

## License

MIT. See `LICENSE`.
