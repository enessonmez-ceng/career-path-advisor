"""
Opportunity Researcher
Retrieves internships, jobs and courses for a user profile from the local
ChromaDB vector store.

Retrieval order:
    1. Semantic search: the profile (skills + target role + gaps) is embedded
       and compared with opportunity embeddings by cosine similarity.
    2. Keyword search: used only when the profile embedding cannot be built.
"""
from typing import List
import logging

logger = logging.getLogger(__name__)


def research_opportunities(
    current_skills: List[str],
    target_role: str,
    skill_gaps: List[str],
    use_database: bool = True,
) -> dict:
    """
    Retrieve opportunities for a user profile, grouped by type.

    Args:
        current_skills: User's current skills
        target_role: Target job role
        skill_gaps: Skills to develop
        use_database: Whether to query the ChromaDB store

    Returns:
        Dict with "internships", "courses", "events", "certifications"
        and "total_found".
    """
    all_opportunities = {
        "internships": [],
        "courses": [],
        "events": [],
        "certifications": [],
    }

    if use_database:
        try:
            from graph.utils.embedding_service import generate_profile_embedding
            from graph.utils.chromadb_client import semantic_search, query_opportunities

            profile_embedding = generate_profile_embedding(
                skills=current_skills or [],
                target_role=target_role,
                education_field="",
                skill_gaps=skill_gaps or [],
            )

            if profile_embedding:
                all_db_results = semantic_search(
                    query_embedding=profile_embedding,
                    match_count=50,
                    match_threshold=0.25,
                )

                for opp in all_db_results:
                    opp_type = opp.get("type", "job")
                    if opp_type in ("internship", "job"):
                        all_opportunities["internships"].append(opp)
                    elif opp_type == "course":
                        all_opportunities["courses"].append(opp)
                    elif opp_type == "event":
                        all_opportunities["events"].append(opp)
                    elif opp_type == "certification":
                        all_opportunities["certifications"].append(opp)

                db_total = sum(len(v) for v in all_opportunities.values())
                logger.info(f"[Semantic] Found {db_total} opportunities in ChromaDB")
            else:
                logger.warning("[Semantic] Could not build profile embedding, falling back to keyword search")
                search_keywords = list(set(
                    (current_skills or []) + (skill_gaps or []) + [target_role]
                ))
                db_internships = query_opportunities(opp_type="internship", keywords=search_keywords, limit=15)
                db_jobs = query_opportunities(opp_type="job", keywords=search_keywords, limit=10)
                all_opportunities["internships"].extend(db_internships + db_jobs)
                db_courses = query_opportunities(opp_type="course", keywords=search_keywords, limit=15)
                all_opportunities["courses"].extend(db_courses)

        except Exception as e:
            logger.exception(f"[Semantic] Search error: {e}")

    # Pre-sort by any existing score; the match node re-ranks afterwards.
    for category in all_opportunities:
        all_opportunities[category] = sorted(
            all_opportunities[category],
            key=lambda x: x.get("match_score", 0),
            reverse=True,
        )

    all_opportunities["total_found"] = sum(len(v) for v in all_opportunities.values())

    return all_opportunities
