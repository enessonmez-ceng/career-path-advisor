"""
Research Node
Retrieves internships, jobs and courses for the user profile.
"""
from graph.state import CareerState
from graph.chains.opportunity_researcher import research_opportunities


def research_node(state: CareerState) -> dict:
    """
    Retrieve opportunities for the user's skills, target role and role gaps.

    Runs in parallel with analyze. It reads the deterministic role_gaps
    computed in extract, not the LLM's skill_gaps, which do not exist yet.
    Defined as a sync function so LangGraph runs it in a worker thread and
    the blocking embedding / ChromaDB calls overlap with the LLM call.

    Reads: current_skills, target_role, resolved_role, role_gaps
    Writes: internship_recommendations, course_recommendations,
            event_recommendations, certification_recommendations
    """
    current_skills = state.get("current_skills", [])
    target_role = state.get("resolved_role") or state.get("target_role") or ""
    skill_names = [s.get("name", "") for s in current_skills if s.get("name")]

    results = research_opportunities(
        current_skills=skill_names,
        target_role=target_role,
        skill_gaps=state.get("role_gaps", []),
    )

    return {
        "internship_recommendations": results.get("internships", []),
        "course_recommendations": results.get("courses", []),
        "event_recommendations": results.get("events", []),
        "certification_recommendations": results.get("certifications", []),
    }
