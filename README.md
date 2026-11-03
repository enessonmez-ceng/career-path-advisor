# Career Path Advisor

AI-powered career guidance platform that analyzes a CV/resume, extracts skills, identifies gaps, and recommends relevant internships, courses, events, and certifications.

## Overview

Career Path Advisor helps users answer three questions:

- What skills do I already have?
- What gaps do I have for a target role?
- What opportunities should I pursue next?

The app accepts a CV upload, runs a multi-step LangGraph pipeline, and returns:

- extracted skills with categories and confidence/experience estimates
- gap analysis against a target role
- recommendation cards for internships, courses, events, and certifications
- a development roadmap and summary report

## Current architecture

The project is split into a Python backend and a TypeScript frontend.

### Backend

- FastAPI app in `backend/main.py`
- LangGraph workflow in `backend/graph/graph.py`
- LLM-based CV parsing and skill extraction using Groq models
- deterministic match scoring with custom Python logic in `backend/graph/utils/skill_matcher.py`
- vector search using ChromaDB and OpenAI embeddings
- opportunity recommendation data seeded from synthetic course data and local vector storage

### Frontend

- Next.js app in `frontend/`
- drag-and-drop CV upload
- role input field for optional target role
- dashboard view for skills and recommendations
- reusable UI cards for opportunity display

## Tech stack

### Backend

- Python 3.13+
- FastAPI
- LangGraph + LangChain
- Groq models (`llama-3.1-8b-instant`)
- OpenAI embeddings (`text-embedding-3-small`)
- ChromaDB
- Pydantic
- Python document loaders for PDF, DOCX, and TXT

### Frontend

- Next.js 16
- React 19
- TypeScript
- Tailwind CSS

## Repository structure

```text
career-path-advisor/
├── backend/
│   ├── main.py
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── .env.example
│   ├── graph/
│   │   ├── graph.py
│   │   ├── state.py
│   │   ├── consts.py
│   │   ├── chains/
│   │   │   ├── cv_parser.py
│   │   │   ├── skill_extractor.py
│   │   │   ├── gap_analyzer.py
│   │   │   ├── opportunity_researcher.py
│   │   │   ├── reviewer.py
│   │   │   └── roadmap_gen.py
│   │   ├── nodes/
│   │   │   ├── parse.py
│   │   │   ├── extract.py
│   │   │   ├── analyze.py
│   │   │   ├── research.py
│   │   │   ├── match.py
│   │   │   ├── generate.py
│   │   │   └── review.py
│   │   └── utils/
│   │       ├── skill_matcher.py
│   │       ├── chromadb_client.py
│   │       ├── embedding_service.py
│   │       ├── cache_service.py
│   │       ├── document_loader.py
│   │       └── skill_database.py
│   ├── tests/
│   │   └── test_core.py
│   ├── seed_courses.py
│   ├── seed_linkedin_data.py
│   └── chroma_db/ (local runtime data, not committed)
├── data/
│   ├── industry_requirements.json
│   └── skills_taxonomy.json
├── frontend/
│   ├── package.json
│   ├── next.config.ts
│   ├── tsconfig.json
│   └── src/
│       ├── app/
│       ├── components/
│       └── globals.css
├── README.md
├── LICENSE
├── .gitignore
└── .github/
```

## Workflow

The main graph flow is:

```text
parse -> extract -> analyze + research -> match -> end
```

### What happens

1. `parse` reads the uploaded CV and extracts structured data.
2. `extract` identifies skills, categories, and estimated experience levels.
3. `analyze` compares skills against the target role and highlights gaps.
4. `research` looks for relevant opportunities in the local ChromaDB vector store.
5. `match` ranks all opportunities using a deterministic hybrid score.

## Features

- CV upload for `.pdf`, `.docx`, and `.txt`
- optional target role input
- structured JSON response for skills, strengths, gaps, and recommendations
- ranking for internships, courses, events, and certifications
- local vector search for opportunity recommendation matching
- fast Python-based matching logic without depending on a second LLM round-trip for ranking

## Local development

### Prerequisites

- Python 3.13+
- Node.js 18+
- npm
- an OpenAI API key for embeddings
- a Groq API key for LLM-based parsing and analysis

### Backend setup

```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Then edit `.env` and add your keys:

```env
OPENAI_API_KEY=your_openai_key
GROQ_API_KEY=your_groq_key
LANGSMITH_TRACING=true
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGSMITH_API_KEY=your_langsmith_api_key
LANGSMITH_PROJECT="career-path-advisor"
```

Start the API:

```bash
uvicorn main:app --reload
```

The app will run on `http://localhost:8000`.

### Frontend setup

```bash
cd frontend
npm install
npm run dev
```

The frontend runs on `http://localhost:3000` by default.

## API

### Health check

```http
GET /health
```

Returns a basic status response.

### Analyze CV

```http
POST /analyze
```

Form-data:

- `file`: uploaded CV document
- `target_role`: optional string

Example:

```bash
curl -X POST http://localhost:8000/analyze \
  -F "file=@resume.pdf" \
  -F "target_role=Backend Developer"
```

### Available roles

```http
GET /roles
```

Returns the list of supported target roles defined in `data/industry_requirements.json`.

## Data files

- `data/skills_taxonomy.json`: normalized skill categories used by the system
- `data/industry_requirements.json`: descriptions and required skills for different roles

## Testing

```bash
cd backend
pytest tests/ -v
```

The repository includes tests for:

- match score calculations
- skill validation
- cache behavior
- ranking logic

## Notes

- The active production-style vector store in this codebase is ChromaDB, not Supabase.
- The vector search uses OpenAI embeddings and cosine similarity.
- The matching algorithm is intentionally deterministic and does not rely on a second LLM scoring call.

## License

This project is licensed under the MIT License. See `LICENSE` for details.
