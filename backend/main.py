"""
Career Path Advisor - FastAPI Entry Point
Provides REST API endpoints for CV analysis and career recommendations.
"""
import logging
import os
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

# Load environment variables BEFORE importing graph modules
# (chains initialize ChatGroq at module level, requiring GROQ_API_KEY)
load_dotenv()

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from graph.graph import career_advisor_graph
from graph.utils.document_loader import SUPPORTED_FORMATS, get_document_content
from graph.utils.input_guard import prepare_cv_text

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("career_path_advisor")

MAX_UPLOAD_BYTES = int(float(os.getenv("MAX_UPLOAD_MB", "5")) * 1024 * 1024)
ALLOWED_ORIGINS = [
    o.strip() for o in os.getenv("ALLOWED_ORIGINS", "http://localhost:3000").split(",") if o.strip()
]

# Create FastAPI app
app = FastAPI(
    title="Career Path Advisor API",
    description="AI-powered career development assistant that analyzes CVs and provides personalized recommendations.",
    version="1.1.0",
)

# CORS: only the configured frontend origins; no cookies are used
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    """Attach a request id and log the duration of every request."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start) * 1000
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-ms"] = f"{elapsed_ms:.1f}"
    logger.info("%s %s %s %.1fms id=%s", request.method, request.url.path,
                response.status_code, elapsed_ms, request_id)
    return response


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "ok", "message": "Career Path Advisor API is running"}


@app.post("/analyze")
async def analyze_cv(
    request: Request,
    file: UploadFile = File(...),
    target_role: Optional[str] = Form(None),
):
    """
    Analyze a CV file and return career recommendations.

    Args:
        file: Uploaded CV file (PDF, DOCX, or TXT), at most MAX_UPLOAD_MB
        target_role: Optional target job role for gap analysis

    Returns:
        Skills, gaps, ranked recommendations and input warnings
    """
    # Validate file extension
    file_ext = Path(file.filename or "").suffix.lower()
    if file_ext not in SUPPORTED_FORMATS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format: {file_ext}. Supported: {SUPPORTED_FORMATS}",
        )

    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )

    # Save uploaded file to temp location
    temp_dir = tempfile.mkdtemp()
    # Keep only the base name so a crafted filename cannot escape temp_dir
    temp_path = os.path.join(temp_dir, Path(file.filename).name)

    try:
        with open(temp_path, "wb") as buffer:
            buffer.write(content)

        # Extract document content
        document_content = get_document_content(temp_path)

        if not document_content.strip():
            raise HTTPException(
                status_code=400,
                detail="Could not extract any content from the uploaded file.",
            )

        # Normalise, screen for prompt injection and mask contact details
        guarded = prepare_cv_text(document_content)

        # Build initial state
        initial_state = {
            "document_content": guarded["text"],
            "document_type": "cv",
            "target_role": target_role or "",
            "name": "",
            "email": guarded["email"],
            "current_skills": [],
            "experiences": [],
            "education": [],
            "resolved_role": None,
            "role_gaps": [],
            "skill_gaps": [],
            "strengths": [],
            "areas_to_improve": [],
            "internship_recommendations": [],
            "course_recommendations": [],
            "event_recommendations": [],
            "certification_recommendations": [],
        }

        # Run the career advisor graph asynchronously
        result = await career_advisor_graph.ainvoke(initial_state)

        # Build response (serialize SkillLevel enums to strings)
        def serialize_skills(skills):
            serialized = []
            for s in skills:
                item = dict(s)
                if hasattr(item.get("level"), "value"):
                    item["level"] = item["level"].value
                serialized.append(item)
            return serialized

        def serialize_gaps(gaps):
            serialized = []
            for g in gaps:
                item = dict(g)
                if hasattr(item.get("current_level"), "value"):
                    item["current_level"] = item["current_level"].value
                if hasattr(item.get("target_level"), "value"):
                    item["target_level"] = item["target_level"].value
                serialized.append(item)
            return serialized

        return {
            "name": result.get("name", ""),
            "email": result.get("email"),
            "target_role": result.get("target_role", ""),
            "resolved_role": result.get("resolved_role"),
            "role_gaps": result.get("role_gaps", []),
            "current_skills": serialize_skills(result.get("current_skills", [])),
            "experiences": result.get("experiences", []),
            "education": result.get("education", []),
            "skill_gaps": serialize_gaps(result.get("skill_gaps", [])),
            "strengths": result.get("strengths", []),
            "areas_to_improve": result.get("areas_to_improve", []),
            "internship_recommendations": result.get("internship_recommendations", []),
            "course_recommendations": result.get("course_recommendations", []),
            "event_recommendations": result.get("event_recommendations", []),
            "certification_recommendations": result.get("certification_recommendations", []),
            "warnings": guarded["warnings"],
        }

    except HTTPException:
        raise
    except Exception:
        request_id = getattr(request.state, "request_id", "-")
        logger.exception("CV analysis failed id=%s", request_id)
        raise HTTPException(
            status_code=500,
            detail=f"The CV could not be analyzed. Reference: {request_id}",
        )
    finally:
        # Clean up temp files
        shutil.rmtree(temp_dir, ignore_errors=True)


@app.get("/cache/stats")
async def cache_stats():
    """Hit/miss counters for the LLM and embedding caches."""
    from graph.utils.cache_service import get_all_cache_stats
    return get_all_cache_stats()


@app.get("/roles")
async def get_available_roles():
    """Get list of available target roles."""
    from graph.utils.skill_database import get_available_roles
    return {"roles": get_available_roles()}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
