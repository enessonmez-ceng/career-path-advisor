"""
Analyze Node
Analyzes skill gaps between current skills and target role requirements.
"""
from graph.state import CareerState, SkillLevel
from graph.chains.gap_analyzer import analyze_skill_gaps
from graph.utils.skill_database import get_skills_for_role


def analyze_node(state: CareerState) -> dict:
    """
    Analyze the gap between current skills and target role requirements.
    
    Reads: current_skills, target_role, experiences, resolved_role, role_gaps
    Writes: skill_gaps, strengths, areas_to_improve
    """
    current_skills = state.get("current_skills", [])
    target_role = state.get("target_role") or "Not specified"
    experiences = state.get("experiences", [])
    
    # Extract skill names for the analyzer
    skill_names = [s.get("name", "") for s in current_skills if s.get("name")]
    
    # Build experience summary
    experience_summary = ""
    for exp in experiences:
        experience_summary += (
            f"- {exp.get('title', '')} at {exp.get('company', '')} "
            f"({exp.get('duration', '')})\n"
        )
    
    # Ground the LLM in the role file when the target role is a known role
    role_requirements = ""
    resolved_role = state.get("resolved_role")
    if resolved_role:
        required = get_skills_for_role(resolved_role)
        role_requirements = (
            f"Role: {resolved_role}\n"
            f"Must have: {', '.join(required.get('must_have', []))}\n"
            f"Nice to have: {', '.join(required.get('nice_to_have', []))}\n"
            f"Missing from the candidate's skills: {', '.join(state.get('role_gaps', [])) or 'none'}"
        )

    # Run the gap analysis
    gap_result = analyze_skill_gaps(
        current_skills=skill_names,
        target_role=target_role,
        experience_summary=experience_summary,
        role_requirements=role_requirements,
    )
    
    # Convert gap items to state format
    level_map = {
        "beginner": SkillLevel.BEGINNER,
        "intermediate": SkillLevel.INTERMEDIATE,
        "advanced": SkillLevel.ADVANCED,
        "expert": SkillLevel.EXPERT,
    }
    
    skill_gaps = []
    for gap in gap_result.skill_gaps:
        skill_gaps.append({
            "skill": gap.skill,
            "current_level": level_map.get(
                gap.current_level.lower(), None
            ) if gap.current_level else None,
            "target_level": level_map.get(
                gap.target_level.lower(), SkillLevel.INTERMEDIATE
            ),
            "priority": gap.priority,
            "recommendation": gap.recommendation,
        })
    
    return {
        "skill_gaps": skill_gaps,
        "strengths": gap_result.strengths,
        "areas_to_improve": gap_result.areas_to_improve,
    }
