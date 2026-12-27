"""
Offline benchmark for the deterministic parts of the pipeline.

Synthetic and reproducible: every profile is generated from the skill lists in
data/industry_requirements.json and data/skills_taxonomy.json with a fixed
seed, then rendered with realistic surface noise (case, aliases such as
"Postgres", suffixes such as "React.js", spacing, one-character typos). No API
key or external data is needed.

Tasks:
  1. normalization  - does a noisy skill map back to its canonical form?
  2. gap_detection  - missing skills for a role, old exact-lowercase matching
                      vs. canonical matching (precision / recall / F1)
  3. role_recovery  - rank the 8 roles for a profile built from one of them;
                      hybrid weights are tuned on a train split and reported
                      on a separate test split (top-1 accuracy, MRR)

Run:
    cd backend
    uv run python -m eval.benchmark            # prints a table, writes eval/results.json
"""
import itertools
import json
import random
import sys
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from graph.utils.llm_validator import SKILL_ALIASES, _known_skill_names, canonical_skill
from graph.utils.role_gaps import compute_role_gaps
from graph.utils.skill_database import get_available_roles, get_skills_for_role
from graph.utils.skill_matcher import HYBRID_WEIGHTS_SKILLS_ONLY, calculate_match_score

RESULTS_PATH = Path(__file__).resolve().parent / "results.json"

# canonical -> surface forms that people write
_REVERSE_ALIASES: Dict[str, List[str]] = {}
for alias, target in SKILL_ALIASES.items():
    if alias != target:
        _REVERSE_ALIASES.setdefault(target, []).append(alias)
_JS_SUFFIX = {"react", "vue", "angular", "next.js", "node.js", "express"}


def _typo(word: str, rng: random.Random) -> str:
    """One adjacent swap, drop or duplicate inside the word (not the first letter)."""
    if len(word) < 5:
        return word
    i = rng.randrange(1, len(word) - 1)
    op = rng.choice(["swap", "drop", "dup"])
    if op == "swap":
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]
    if op == "drop":
        return word[:i] + word[i + 1:]
    return word[:i] + word[i] + word[i:]


def render(skill: str, rng: random.Random, typo_rate: float = 0.15) -> str:
    """Write a skill the way a CV might: different case, alias, suffix or typo."""
    base = canonical_skill(skill)
    options = [skill, skill.upper(), skill.title(), f" {skill} ", f"{skill}."]
    options += _REVERSE_ALIASES.get(base, [])
    if base in _JS_SUFFIX and not base.endswith(".js"):
        options += [f"{skill}.js", f"{skill}JS"]
    surface = rng.choice(options)
    if rng.random() < typo_rate:
        surface = _typo(surface.strip(), rng)
    return surface


def _role_skills(role: str) -> Dict[str, List[str]]:
    req = get_skills_for_role(role)
    return {"must": req.get("must_have", []), "nice": req.get("nice_to_have", [])}


def _make_profile(role: str, rng: random.Random, others: List[str]) -> Dict:
    """Profile that has 30-80% of a role's required skills plus unrelated skills."""
    req = _role_skills(role)
    required = req["must"] + req["nice"]
    have = rng.sample(required, k=max(1, round(len(required) * rng.uniform(0.3, 0.8))))
    noise = rng.sample(others, k=rng.randint(1, 4))
    return {"role": role, "have": have, "noise": noise, "required": required}


# ═══════════════════════════════════════════════════════════
# 1. NORMALIZATION
# ═══════════════════════════════════════════════════════════

def bench_normalization(n_per_skill: int = 5, seed: int = 0) -> Dict:
    rng = random.Random(seed)
    known = sorted(_known_skill_names())
    total = correct = 0
    for skill in known:
        for _ in range(n_per_skill):
            total += 1
            correct += canonical_skill(render(skill, rng, typo_rate=0.3)) == canonical_skill(skill)

    # Distinct known skills must stay distinct
    canon = [canonical_skill(s) for s in known]
    merged = len(canon) - len(set(canon))
    return {"variants": total, "accuracy": round(correct / total, 3),
            "known_skills": len(known), "distinct_skills_merged": merged}


# ═══════════════════════════════════════════════════════════
# 2. GAP DETECTION
# ═══════════════════════════════════════════════════════════

def _prf(pred: set, gold: set) -> tuple:
    tp = len(pred & gold)
    return tp, len(pred) - tp, len(gold) - tp


def bench_gap_detection(profiles_per_role: int = 50, seed: int = 1) -> Dict:
    rng = random.Random(seed)
    roles = get_available_roles()
    others = sorted(_known_skill_names())
    counts = {"exact_lowercase": [0, 0, 0], "canonical": [0, 0, 0]}

    for role in roles:
        for _ in range(profiles_per_role):
            p = _make_profile(role, rng, others)
            gold = {canonical_skill(s) for s in p["required"]} - {canonical_skill(s) for s in p["have"]}
            user = [render(s, rng) for s in p["have"] + p["noise"]]

            # Old behaviour: lowercase + strip, exact comparison
            user_lower = {u.lower().strip() for u in user}
            old = {canonical_skill(s) for s in p["required"] if s.lower().strip() not in user_lower}

            gaps = compute_role_gaps(user, role)
            new = {canonical_skill(s) for s in gaps["must_have_missing"] + gaps["nice_to_have_missing"]}

            for name, pred in (("exact_lowercase", old), ("canonical", new)):
                tp, fp, fn = _prf(pred, gold)
                counts[name][0] += tp
                counts[name][1] += fp
                counts[name][2] += fn

    out = {"profiles": profiles_per_role * len(roles)}
    for name, (tp, fp, fn) in counts.items():
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        out[name] = {"precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3)}
    return out


# ═══════════════════════════════════════════════════════════
# 3. ROLE RECOVERY + WEIGHT TUNING
# ═══════════════════════════════════════════════════════════

def _role_profiles(n_per_role: int, seed: int) -> List[Dict]:
    rng = random.Random(seed)
    others = sorted(_known_skill_names())
    profiles = []
    for role in get_available_roles():
        for _ in range(n_per_role):
            p = _make_profile(role, rng, others)
            p["user"] = [render(s, rng) for s in p["have"] + p["noise"]]
            profiles.append(p)
    return profiles


def _evaluate_weights(profiles: List[Dict], weights: Dict[str, float]) -> Dict:
    roles = get_available_roles()
    role_skills = {r: _role_skills(r)["must"] + _role_skills(r)["nice"] for r in roles}
    top1 = rr = 0.0
    for p in profiles:
        scores = {
            r: calculate_match_score(p["user"], role_skills[r], weights=weights)["final_score"]
            for r in roles
        }
        # Ties are broken against the correct role, so a weight set cannot win by ties
        ranked = sorted(roles, key=lambda r: (scores[r], r != p["role"]), reverse=True)
        rank = ranked.index(p["role"]) + 1
        top1 += rank == 1
        rr += 1.0 / rank
    n = len(profiles)
    return {"top1": round(top1 / n, 3), "mrr": round(rr / n, 3)}


def bench_role_recovery(n_train: int = 40, n_test: int = 40) -> Dict:
    train = _role_profiles(n_train, seed=2)
    test = _role_profiles(n_test, seed=3)

    grid = []
    steps = [i / 20 for i in range(21)]
    for w, c in itertools.product(steps, steps):
        o = round(1 - w - c, 2)
        if o >= 0:
            grid.append({"weighted": w, "coverage": c, "overlap": o})

    best = max(grid, key=lambda wts: (_evaluate_weights(train, wts)["mrr"], -abs(wts["overlap"] - 0.15)))
    default = dict(HYBRID_WEIGHTS_SKILLS_ONLY)
    test_default = _evaluate_weights(test, default)
    test_tuned = _evaluate_weights(test, best)
    keep_default = test_tuned["mrr"] <= test_default["mrr"]
    return {
        "train_profiles": len(train),
        "test_profiles": len(test),
        "default_weights": default,
        "tuned_weights": best,
        "test_default": test_default,
        "test_tuned": test_tuned,
        "decision": "keep default weights (tuning does not improve test MRR)" if keep_default
                    else "tuned weights improve test MRR",
    }


def main() -> None:
    results = {
        "normalization": bench_normalization(),
        "gap_detection": bench_gap_detection(),
        "role_recovery": bench_role_recovery(),
    }
    RESULTS_PATH.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")

    n, g, r = results["normalization"], results["gap_detection"], results["role_recovery"]
    print(f"Normalization  {n['variants']} variants  accuracy {n['accuracy']:.3f}  "
          f"(distinct known skills merged: {n['distinct_skills_merged']})")
    print(f"Gap detection  {g['profiles']} profiles")
    for name in ("exact_lowercase", "canonical"):
        m = g[name]
        print(f"  {name:<16} P {m['precision']:.3f}  R {m['recall']:.3f}  F1 {m['f1']:.3f}")
    print(f"Role recovery  test {r['test_profiles']} profiles")
    print(f"  default {r['default_weights']}  top1 {r['test_default']['top1']:.3f}  MRR {r['test_default']['mrr']:.3f}")
    print(f"  tuned   {r['tuned_weights']}  top1 {r['test_tuned']['top1']:.3f}  MRR {r['test_tuned']['mrr']:.3f}")
    print(f"  decision: {r['decision']}")


if __name__ == "__main__":
    main()
