"""
Role Gaps
Deterministic skill gaps against the role definitions in
data/industry_requirements.json.

The gaps are computed before the graph fans out, so both the LLM gap analysis
and the retrieval step see the same, grounded list of missing skills.
"""
from typing import Dict, List, Optional

from graph.utils.llm_validator import canonical_skill
from graph.utils.skill_database import get_available_roles, get_skills_for_role

# Keywords that identify a known role in free-text titles ("ML Engineering Intern")
ROLE_KEYWORDS = {
    "AI/ML Engineer": ["machine learning", "ml engineer", "ai engineer", "ml ", "ai/ml", "llm", "nlp", "deep learning", "mlops", "ai research"],
    "Data Scientist": ["data scien", "data analyst", "analytics"],
    "Full Stack Developer": ["full stack", "fullstack", "full-stack"],
    "Backend Developer": ["backend", "back-end", "back end", "api developer", "server"],
    "Frontend Developer": ["frontend", "front-end", "front end", "ui developer", "web developer"],
    "DevOps Engineer": ["devops", "sre", "site reliability", "platform engineer", "cloud engineer"],
    "Mobile Developer": ["mobile", "android", "ios", "flutter", "react native"],
    "Cybersecurity Analyst": ["security", "cyber", "pentest", "soc analyst"],
}


def resolve_role(target_role: Optional[str]) -> Optional[str]:
    """
    Map a free-text target role to one of the known roles, or None.

    Checks an exact (case-insensitive) name, then role keywords, then a fuzzy
    match on the role names.
    """
    if not target_role or not target_role.strip():
        return None
    roles = get_available_roles()
    text = f" {target_role.strip().lower()} "

    for role in roles:
        if role.lower() == text.strip():
            return role

    for role, keywords in ROLE_KEYWORDS.items():
        if role in roles and any(k in text for k in keywords):
            return role

    try:
        from rapidfuzz import fuzz, process

        match = process.extractOne(text.strip(), roles, scorer=fuzz.token_set_ratio, score_cutoff=80)
        if match:
            return match[0]
    except ImportError:
        pass
    return None


def compute_role_gaps(user_skills: List[str], target_role: Optional[str]) -> Dict:
    """
    Compare the user's skills with a role's requirements.

    Returns:
        {
            "role": resolved role name or None,
            "must_have_missing": [...],
            "nice_to_have_missing": [...],
            "covered": [...],          # required skills the user has
            "must_have_coverage": 0.6, # share of must-have skills covered
        }
    """
    role = resolve_role(target_role)
    result = {
        "role": role,
        "must_have_missing": [],
        "nice_to_have_missing": [],
        "covered": [],
        "must_have_coverage": 0.0,
    }
    if role is None:
        return result

    user = {canonical_skill(s) for s in user_skills if s}
    required = get_skills_for_role(role)
    must = required.get("must_have", [])
    nice = required.get("nice_to_have", [])

    result["must_have_missing"] = [s for s in must if canonical_skill(s) not in user]
    result["nice_to_have_missing"] = [s for s in nice if canonical_skill(s) not in user]
    result["covered"] = [s for s in must + nice if canonical_skill(s) in user]
    if must:
        result["must_have_coverage"] = round(1 - len(result["must_have_missing"]) / len(must), 3)
    return result
