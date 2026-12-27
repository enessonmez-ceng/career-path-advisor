"""
Skill Matcher
Deterministic, explainable scoring of a user profile against opportunities.
No LLM call: the same input always gives the same score and explanation.

Components:
  1. Set-based: Jaccard, overlap coefficient, skill coverage
  2. Category-weighted skill match
  3. TF-IDF cosine similarity between free texts (optional)
  4. A weighted hybrid of the above
"""

from typing import List, Dict, Optional


# ═══════════════════════════════════════════════════════════
# 1. SET-BASED MATCHING
# ═══════════════════════════════════════════════════════════

def jaccard_similarity(set_a: set, set_b: set) -> float:
    """
    Jaccard index: |A ∩ B| / |A ∪ B|

    Example:
        user_skills = {"python", "react", "sql"}
        job_skills  = {"python", "java", "sql", "docker"}
        jaccard = 2/5 = 0.40
    """
    if not set_a or not set_b:
        return 0.0
    intersection = set_a & set_b
    union = set_a | set_b
    return len(intersection) / len(union)


def overlap_coefficient(set_a: set, set_b: set) -> float:
    """
    Overlap coefficient: |A ∩ B| / min(|A|, |B|)
    Share of the smaller set that overlaps.

    Unlike Jaccard, a user with 3 skills against a 10-skill posting can still
    score high if all 3 of their skills are relevant.
    """
    if not set_a or not set_b:
        return 0.0
    intersection = set_a & set_b
    return len(intersection) / min(len(set_a), len(set_b))


def skill_coverage(user_skills: set, required_skills: set) -> float:
    """
    Share of the required skills the user has.

    Formula: |user ∩ required| / |required|

    Example:
        required = {"python", "react", "docker", "sql"}
        user     = {"python", "sql", "javascript"}
        coverage = 2/4 = 0.50
    """
    if not required_skills:
        return 0.0
    matched = user_skills & required_skills
    return len(matched) / len(required_skills)


# ═══════════════════════════════════════════════════════════
# 2. WEIGHTED MATCHING
# ═══════════════════════════════════════════════════════════

# Weight per skill category
SKILL_WEIGHTS = {
    "programming_language": 1.0,    # Python, Java, C++
    "framework":           0.8,     # React, Django, Spring
    "database":            0.7,     # PostgreSQL, MongoDB
    "tool":                0.5,     # Git, Docker, Jira
    "soft_skill":          0.3,     # Communication, teamwork
    "default":             0.6,
}


def weighted_match_score(
    user_skills: List[str],
    job_skills: List[str],
    skill_categories: Dict[str, str] = None,
) -> Dict:
    """
    Category-weighted match score.

    Each skill has a category and weight, so a missing programming language
    (weight 1.0) costs more than a missing tool (weight 0.5).
    
    Args:
        user_skills: User's skills
        job_skills: Skills the posting requires
        skill_categories: Category per skill {"python": "programming_language", ...}
    
    Returns:
        Dict with score, matched_skills, missing_skills, details
    """
    if not job_skills:
        return {
            "score": 0.0, 
            "matched_skills": [], 
            "missing_skills": [], 
            "coverage_pct": 0.0,
            "total_required": 0,
            "total_matched": 0,
            "details": "No job skills"
        }

    if skill_categories is None:
        skill_categories = {}

    user_set = {s.lower().strip() for s in user_skills}
    job_set = {s.lower().strip() for s in job_skills}

    matched = user_set & job_set
    missing = job_set - user_set

    # Weighted score
    total_weight = 0.0
    matched_weight = 0.0

    for skill in job_set:
        category = skill_categories.get(skill, "default")
        weight = SKILL_WEIGHTS.get(category, SKILL_WEIGHTS["default"])
        total_weight += weight
        if skill in matched:
            matched_weight += weight

    score = matched_weight / total_weight if total_weight > 0 else 0.0

    return {
        "score": round(score, 3),
        "matched_skills": sorted(list(matched)),
        "missing_skills": sorted(list(missing)),
        "coverage_pct": round(len(matched) / len(job_set) * 100, 1),
        "total_required": len(job_set),
        "total_matched": len(matched),
    }


# ═══════════════════════════════════════════════════════════
# 3. TF-IDF MATCHING
# ═══════════════════════════════════════════════════════════

def tfidf_similarity(user_text: str, job_texts: List[str]) -> List[float]:
    """
    TF-IDF + cosine similarity between free texts, e.g. a CV summary
    against posting descriptions. Requires scikit-learn.
    
    Args:
        user_text: User profile / CV text
        job_texts: Posting descriptions
    
    Returns:
        Similarity per posting (0.0-1.0)
    """
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity
    except ImportError:
        print("scikit-learn is not installed; TF-IDF score set to 0")
        return [0.0] * len(job_texts)

    if not user_text or not job_texts:
        return [0.0] * len(job_texts)

    # First document is the user
    all_texts = [user_text] + job_texts

    # Fit TF-IDF
    vectorizer = TfidfVectorizer(
        stop_words="english",
        max_features=1000,
        ngram_range=(1, 2),  # unigrams + bigrams
    )
    tfidf_matrix = vectorizer.fit_transform(all_texts)

    # User vector vs every posting vector
    similarities = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:])

    return similarities[0].tolist()


# ═══════════════════════════════════════════════════════════
# 4. HYBRID SCORE
# ═══════════════════════════════════════════════════════════

def calculate_match_score(
    user_skills: List[str],
    job_skills: List[str],
    user_text: str = "",
    job_text: str = "",
    skill_categories: Dict[str, str] = None,
) -> Dict:
    """
    Main score combining all components.

    Formula:
        final_score = 0.4 * weighted_skill_score 
                    + 0.3 * coverage_score
                    + 0.2 * tfidf_score   (only when both texts exist)
                    + 0.1 * overlap_score

    No LLM call; fully deterministic.
    
    Returns:
        Dict with final_score, breakdown, matched/missing skills
    """
    user_set = {s.lower().strip() for s in user_skills}
    job_set = {s.lower().strip() for s in job_skills}

    # 1. Weighted match
    weighted = weighted_match_score(user_skills, job_skills, skill_categories)

    # 2. Coverage
    coverage = skill_coverage(user_set, job_set)

    # 3. Overlap
    overlap = overlap_coefficient(user_set, job_set)

    # 4. TF-IDF (only if text available)
    tfidf_score = 0.0
    if user_text and job_text:
        scores = tfidf_similarity(user_text, [job_text])
        tfidf_score = scores[0] if scores else 0.0

    # Hybrid score
    if user_text and job_text:
        final = (
            0.4 * weighted["score"]
            + 0.3 * coverage
            + 0.2 * tfidf_score
            + 0.1 * overlap
        )
    else:
        # No text: skill-based only
        final = (
            0.5 * weighted["score"]
            + 0.35 * coverage
            + 0.15 * overlap
        )

    return {
        "final_score": round(final, 3),
        "breakdown": {
            "weighted_skill_score": weighted["score"],
            "coverage_score": round(coverage, 3),
            "overlap_score": round(overlap, 3),
            "tfidf_score": round(tfidf_score, 3),
        },
        "matched_skills": weighted["matched_skills"],
        "missing_skills": weighted["missing_skills"],
        "coverage_pct": weighted["coverage_pct"],
        "explanation": _generate_explanation(weighted, coverage, final),
    }


def _generate_explanation(weighted: Dict, coverage: float, final: float) -> str:
    """
    Human-readable summary of a match. Deterministic, unlike an LLM-written
    explanation.
    """
    matched_count = weighted["total_matched"]
    required_count = weighted["total_required"]
    pct = weighted["coverage_pct"]

    if final >= 0.7:
        level = "Strong match"
    elif final >= 0.4:
        level = "Moderate match"
    else:
        level = "Weak match"

    parts = [
        f"{level}: {matched_count}/{required_count} required skills covered ({pct}%)."
    ]

    if weighted["missing_skills"]:
        missing_str = ", ".join(weighted["missing_skills"][:5])
        parts.append(f"Missing: {missing_str}.")

    return " ".join(parts)


# ═══════════════════════════════════════════════════════════
# 5. BATCH MATCHING
# ═══════════════════════════════════════════════════════════

def rank_opportunities(
    user_skills: List[str],
    opportunities: List[Dict],
    user_text: str = "",
    top_k: int = 10,
) -> List[Dict]:
    """
    Score and rank opportunities for one user.
    
    Args:
        user_skills: User's skills
        opportunities: Items with "title", "required_skills", "description", ...
        user_text: User profile / CV text
        top_k: Number of results to return
    
    Returns:
        Opportunities sorted by score
    """
    scored = []

    for opp in opportunities:
        job_skills = opp.get("required_skills", [])
        job_text = opp.get("description", "")

        result = calculate_match_score(
            user_skills=user_skills,
            job_skills=job_skills,
            user_text=user_text,
            job_text=job_text,
        )

        scored.append({
            **opp,
            "match_score": result["final_score"],
            "match_breakdown": result["breakdown"],
            "matched_skills": result["matched_skills"],
            "missing_skills": result["missing_skills"],
            "match_explanation": result["explanation"],
        })

    # Highest score first
    scored.sort(key=lambda x: x["match_score"], reverse=True)

    return scored[:top_k]
