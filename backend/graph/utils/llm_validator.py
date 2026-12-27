"""
LLM Output Validator
Checks skills produced by the LLM against a known-skill list:
  1. normalises aliases and typos (alias table, then RapidFuzz)
  2. flags or rejects unknown skills (possible hallucinations)
  3. validates opportunity records (URL, title, skills)

canonical_skill() is used by the matcher and the gap calculation so that
"React.js", "ReactJS" and "react" compare as the same skill.
"""

import re
from functools import lru_cache
from typing import List, Dict, Optional, Tuple


# ═══════════════════════════════════════════════════════════
# KNOWN SKILLS
# ═══════════════════════════════════════════════════════════
# Skills outside this set are treated as unverified, so an invented skill
# such as "Quantumflux Programming" is caught.

KNOWN_SKILLS = {
    # Programming Languages
    "python", "javascript", "typescript", "java", "c++", "c#", "c",
    "go", "rust", "ruby", "php", "swift", "kotlin", "r", "scala",
    "dart", "matlab", "perl", "lua", "haskell", "elixir",

    # Frontend
    "react", "vue", "angular", "svelte", "next.js", "nuxt.js",
    "html", "css", "sass", "tailwind", "bootstrap", "jquery",

    # Backend
    "node.js", "express", "django", "flask", "fastapi", "spring",
    "spring boot", "rails", "laravel", "asp.net", ".net",

    # Database
    "postgresql", "mysql", "mongodb", "redis", "sqlite", "oracle",
    "elasticsearch", "cassandra", "dynamodb", "supabase", "firebase",

    # DevOps & Cloud
    "docker", "kubernetes", "aws", "azure", "gcp", "terraform",
    "jenkins", "github actions", "ci/cd", "nginx", "linux",

    # Data & AI
    "machine learning", "deep learning", "tensorflow", "pytorch",
    "pandas", "numpy", "scikit-learn", "nlp", "computer vision",
    "langchain", "openai", "hugging face", "llm",

    # Tools
    "git", "github", "gitlab", "jira", "figma", "postman",
    "vs code", "intellij", "vim",

    # Soft Skills
    "communication", "teamwork", "leadership", "problem solving",
    "agile", "scrum", "project management",
}

# Common abbreviations and spellings -> canonical name
SKILL_ALIASES = {
    "js": "javascript",
    "ts": "typescript",
    "py": "python",
    "node": "node.js",
    "react.js": "react",
    "vue.js": "vue",
    "angular.js": "angular",
    "postgres": "postgresql",
    "mongo": "mongodb",
    "k8s": "kubernetes",
    "tf": "tensorflow",
    "sk-learn": "scikit-learn",
    "sklearn": "scikit-learn",
    "nextjs": "next.js",
    "fastapi": "fastapi",
    "reactjs": "react",
    "react js": "react",
    "nodejs": "node.js",
    "node js": "node.js",
    "vuejs": "vue",
    "next js": "next.js",
    "golang": "go",
    "cpp": "c++",
    "c sharp": "c#",
    "postgre": "postgresql",
    "postgre sql": "postgresql",
    "ml": "machine learning",
    "dl": "deep learning",
    "huggingface": "hugging face",
    "scikit learn": "scikit-learn",
    "express.js": "express",
    "expressjs": "express",
    "tailwind css": "tailwind",
    "github action": "github actions",
    "rest": "rest api",
    "restful api": "rest api",
    "restful apis": "rest api",
    "rest apis": "rest api",
}


@lru_cache(maxsize=1)
def _known_skill_names() -> frozenset:
    """KNOWN_SKILLS plus every skill named in the taxonomy and role files."""
    names = set(KNOWN_SKILLS)
    try:
        from graph.utils.skill_database import get_skills_taxonomy, get_industry_requirements

        def collect(node):
            if isinstance(node, str):
                names.add(_normalize_text(node))
            elif isinstance(node, list):
                for item in node:
                    collect(item)
            elif isinstance(node, dict):
                for value in node.values():
                    collect(value)

        collect(get_skills_taxonomy().get("categories", {}))
        for role in get_industry_requirements().get("roles", {}).values():
            collect(role.get("required_skills", {}))
    except (OSError, ValueError):
        pass
    # Alias targets must stay canonical even if a data file spells them differently
    return frozenset(n for n in names if n not in SKILL_ALIASES)


def _normalize_text(skill_name: str) -> str:
    """Lowercase, trim, collapse whitespace and drop trailing punctuation."""
    text = re.sub(r"\s+", " ", skill_name.strip().lower())
    return text.rstrip(".,;:")


@lru_cache(maxsize=4096)
def canonical_skill(skill_name: str) -> str:
    """
    Map a skill name to one canonical form.

    Order: alias table, exact known skill, then a conservative typo match
    (at least 5 characters, same first letter, length within 1 character,
    RapidFuzz ratio >= 80). The length rule keeps "reactor" from becoming
    "react" while still fixing "pytohn" or "dokcer".
    Unknown skills are returned normalised but otherwise unchanged.
    """
    normalized = _normalize_text(skill_name)
    if not normalized:
        return normalized
    if normalized in SKILL_ALIASES:
        return SKILL_ALIASES[normalized]

    known = _known_skill_names()
    if normalized in known:
        return normalized

    if len(normalized) >= 5:
        try:
            from rapidfuzz import fuzz, process

            candidates = [
                k for k in known
                if k[:1] == normalized[:1] and abs(len(k) - len(normalized)) <= 1
            ]
            match = process.extractOne(normalized, candidates, scorer=fuzz.ratio, score_cutoff=80)
            if match:
                return match[0]
        except ImportError:
            pass

    return normalized


# ═══════════════════════════════════════════════════════════
# 1. FUZZY MATCHING
# ═══════════════════════════════════════════════════════════

def fuzzy_find_skill(skill_name: str, threshold: int = 80) -> Optional[str]:
    """
    Map a possibly misspelled skill to a known skill.

    Checks exact match, then aliases, then fuzzy match.

    Args:
        skill_name: Skill name produced by the LLM
        threshold: Minimum similarity score (0-100)

    Returns:
        Canonical skill name, or None
    """
    normalized = skill_name.lower().strip()

    # 1. Exact match
    if normalized in KNOWN_SKILLS:
        return normalized

    # 2. Alias
    if normalized in SKILL_ALIASES:
        return SKILL_ALIASES[normalized]

    # 3. Fuzzy match (needs RapidFuzz)
    try:
        from rapidfuzz import fuzz, process
        
        result = process.extractOne(
            normalized,
            KNOWN_SKILLS,
            scorer=fuzz.ratio,
            score_cutoff=threshold,
        )
        if result:
            return result[0]  # (match, score, index)
    except ImportError:
        # Without RapidFuzz: substring check (min 4 characters)
        if len(normalized) >= 4:
            for known in KNOWN_SKILLS:
                if len(known) >= 4 and (normalized in known or known in normalized):
                    return known

    return None


# ═══════════════════════════════════════════════════════════
# 2. LLM OUTPUT VALIDATION
# ═══════════════════════════════════════════════════════════

def validate_skills(
    llm_skills: List[str],
    strict: bool = False,
) -> Dict:
    """
    Validate and normalise the skills the LLM extracted from a CV.

    Args:
        llm_skills: Skills produced by the LLM
        strict: If True, drop unknown skills instead of flagging them

    Returns:
        {
            "validated": [...],     # accepted skills
            "corrected": [...],     # original -> corrected pairs
            "rejected": [...],      # rejected skills with a reason
            "confidence": 0.85,     # share of skills matched directly
        }
    """
    validated = []
    corrected = []
    rejected = []

    for skill in llm_skills:
        normalized = skill.lower().strip()
        
        if not normalized or len(normalized) < 2:
            rejected.append({"original": skill, "reason": "Too short"})
            continue

        if len(normalized) > 50:
            rejected.append({"original": skill, "reason": "Too long (probably a sentence)"})
            continue

        # Exact match
        if normalized in KNOWN_SKILLS:
            validated.append(normalized)
            continue

        # Alias
        if normalized in SKILL_ALIASES:
            correct = SKILL_ALIASES[normalized]
            validated.append(correct)
            corrected.append({"original": skill, "corrected": correct})
            continue

        # Fuzzy match
        match = fuzzy_find_skill(normalized)
        if match:
            validated.append(match)
            if match != normalized:
                corrected.append({"original": skill, "corrected": match})
            continue

        # Unknown skill
        if strict:
            rejected.append({"original": skill, "reason": "Unknown skill"})
        else:
            # Non-strict: keep it but mark it unverified
            validated.append(normalized)
            corrected.append({"original": skill, "corrected": normalized, "note": "Unverified"})

    # Remove duplicates
    validated = list(dict.fromkeys(validated))

    # Confidence score
    total = len(llm_skills)
    if total > 0:
        direct_matches = total - len(corrected) - len(rejected)
        confidence = direct_matches / total
    else:
        confidence = 0.0

    return {
        "validated": validated,
        "corrected": corrected,
        "rejected": rejected,
        "confidence": round(confidence, 2),
        "stats": {
            "input_count": total,
            "validated_count": len(validated),
            "corrected_count": len(corrected),
            "rejected_count": len(rejected),
        }
    }


# ═══════════════════════════════════════════════════════════
# 3. OPPORTUNITY VALIDATION
# ═══════════════════════════════════════════════════════════

def validate_opportunity(opportunity: Dict) -> Dict:
    """
    Validate an opportunity record (job, internship or course).

    Checks:
    - URL present and well formed
    - title present and of sensible length
    - required skills normalised

    Returns:
        {"is_valid": bool, "issues": [...], "cleaned": {...}}
    """
    issues = []
    cleaned = dict(opportunity)

    # URL
    url = opportunity.get("url", "")
    if not url:
        issues.append("Missing URL")
    elif not url.startswith(("http://", "https://")):
        issues.append(f"Invalid URL format: {url}")

    # Title
    title = opportunity.get("title", "")
    if not title:
        issues.append("Missing title")
    elif len(title) < 5:
        issues.append("Title too short")
    elif len(title) > 200:
        cleaned["title"] = title[:200]
        issues.append("Title truncated")

    # Skill validation
    skills = opportunity.get("required_skills", [])
    if skills:
        result = validate_skills(skills, strict=False)
        cleaned["required_skills"] = result["validated"]
        if result["rejected"]:
            issues.append(f"Rejected {len(result['rejected'])} invalid skills")

    is_valid = len([i for i in issues if "Missing" in i]) == 0

    return {
        "is_valid": is_valid,
        "issues": issues,
        "cleaned": cleaned,
    }
