"""
Match Node
Re-scores and ranks the retrieved opportunities against the user profile.
"""
from graph.state import CareerState
from graph.utils.skill_matcher import rank_opportunities, rank_learning_resources


def match_node(state: CareerState) -> dict:
    """
    Rank each recommendation list with the deterministic matcher.

    Jobs, internships and events are ranked by the skills the user has.
    Courses and certifications are ranked by the gaps they cover: the
    deterministic role gaps plus the gaps found by the LLM analysis.

    Reads: *_recommendations, current_skills, strengths, role_gaps, skill_gaps
    Writes: *_recommendations (scored and sorted)
    """
    skill_names = [s.get("name", "") for s in state.get("current_skills", []) if s.get("name")]
    strengths = state.get("strengths", [])
    user_text = " ".join(strengths) if strengths else ""

    llm_gaps = [g.get("skill", "") for g in state.get("skill_gaps", []) if g.get("skill")]
    gap_skills = list(dict.fromkeys(state.get("role_gaps", []) + llm_gaps))

    def rank_by_skills(items: list) -> list:
        if not items:
            return []
        ranked = rank_opportunities(skill_names, items, user_text=user_text, top_k=None)
        return [_with_reason(item) for item in ranked]

    def rank_by_gaps(items: list) -> list:
        if not items:
            return []
        return [_with_reason(item) for item in rank_learning_resources(gap_skills, items)]

    return {
        "internship_recommendations": rank_by_skills(state.get("internship_recommendations", [])),
        "event_recommendations": rank_by_skills(state.get("event_recommendations", [])),
        "course_recommendations": rank_by_gaps(state.get("course_recommendations", [])),
        "certification_recommendations": rank_by_gaps(state.get("certification_recommendations", [])),
    }


def _with_reason(item: dict) -> dict:
    """Expose the matcher's explanation in the `reason` field the UI shows."""
    item["reason"] = item.get("match_explanation", item.get("reason", ""))
    return item
