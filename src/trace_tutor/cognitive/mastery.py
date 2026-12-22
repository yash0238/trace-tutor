"""Cognitive-level mastery model: BKT per (concept x Bloom level) over a prerequisite graph.

Design (see reports/Cognitive level testing research.md):
- Each concept in the NCERT prerequisite graph is tracked at 4 revised-Bloom levels
  (Anderson & Krathwohl, 2001): remember < understand < apply < analyse.
  Four coarse levels, because cognitive abilities differentiate little in young children.
- Each (concept, level) cell is a BKT skill. Its parameters come from BKT fits on real
  ASSISTments data: skills are ranked by difficulty and split into quartiles, easiest
  quartile -> 'remember' ... hardest -> 'analyse'. This is an explicit, testable
  assumption (higher Bloom level = harder), not a finding.
- Policy (the test -> score -> tailored answer -> counter-question loop):
    * pick a concept whose prerequisites are ready (Knowledge Space Theory idea);
    * ask at the lowest Bloom level not yet mastered;
    * correct + level mastered  -> counter-question one level up ("why/how?");
    * wrong                     -> tailored explanation, then a new question at the same level;
    * wrong twice in a row on a concept whose prerequisite is weak -> step back to the prerequisite.
Everything here is plain Python + JSON so it is explainable and stored in the student profile.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

LEVELS = ["remember", "understand", "apply", "analyse"]
LEVEL_INFO = {
    "remember": ("🧩", "Remember", "recall a fact, name or definition"),
    "understand": ("💡", "Understand", "explain the idea in your own words / why it happens"),
    "apply": ("🛠️", "Apply", "use the idea in a new everyday situation or a small problem"),
    "analyse": ("🔍", "Analyse", "compare, find the cause, or spot what is wrong"),
}
MASTERED = 0.85   # classic BKT uses 0.95; lower keeps sessions short for children
READY = 0.6       # prerequisite counts as 'ready enough' to move on

DEFAULT_PARAMS = {  # used only if real-data fits are missing
    "remember": {"p_init": 0.45, "p_learn": 0.25, "p_guess": 0.25, "p_slip": 0.08},
    "understand": {"p_init": 0.3, "p_learn": 0.2, "p_guess": 0.2, "p_slip": 0.1},
    "apply": {"p_init": 0.2, "p_learn": 0.15, "p_guess": 0.2, "p_slip": 0.12},
    "analyse": {"p_init": 0.1, "p_learn": 0.1, "p_guess": 0.2, "p_slip": 0.15},
}


def load_level_params(path: str | Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))["levels"]
    except Exception:
        return DEFAULT_PARAMS


# --------------------------------------------------------------------------- graph
@dataclass
class Concept:
    id: str
    label: str
    grade: int
    subject: str


@dataclass
class ConceptGraph:
    concepts: dict = field(default_factory=dict)   # id -> Concept
    prereqs: dict = field(default_factory=dict)    # id -> [prerequisite ids]

    @classmethod
    def load(cls, path: str | Path) -> "ConceptGraph":
        g = cls()
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            a, b = r["prerequisite_lo"], r["target_lo"]
            for cid in (a, b):
                g.concepts.setdefault(cid, _concept_from_id(cid))
                g.prereqs.setdefault(cid, [])
            g.prereqs[b].append(a)
        return g

    def for_grade(self, grade: int) -> list[Concept]:
        """Concepts up to the student's grade (one grade of look-back included)."""
        return sorted((c for c in self.concepts.values() if c.grade <= grade),
                      key=lambda c: (c.grade, c.label))


SCIENCE_HINTS = ("food", "nutri", "material", "living", "cell", "motion", "force", "light", "reproduction",
                 "chemical", "physical", "heat", "electric", "pressure")


def _concept_from_id(cid: str) -> Concept:
    m = re.match(r"(.+)_g(\d+)$", cid)
    base, grade = (m.group(1), int(m.group(2))) if m else (cid, 6)
    label = base.replace("_", " ").replace(" intro", " (intro)").title().replace(" And ", " & ")
    subject = "Science" if any(h in base for h in SCIENCE_HINTS) else "Mathematics"
    return Concept(cid, label, grade, subject)


# --------------------------------------------------------------------------- student model
class StudentModel:
    """Holds P(known) for every (concept, level) a student has touched."""

    def __init__(self, level_params: dict, state: dict | None = None):
        self.params = level_params
        self.state = dict((state or {}).get("p", {}))
        self.history = list((state or {}).get("history", []))

    # persistence -------------------------------------------------------
    def to_dict(self) -> dict:
        return {"p": self.state, "history": self.history[-300:]}

    # core BKT ----------------------------------------------------------
    def p(self, concept: str, level: str) -> float:
        return self.state.get(f"{concept}|{level}", self.params[level]["p_init"])

    def update(self, concept: str, level: str, correct: bool) -> float:
        pr = self.params[level]
        L = self.p(concept, level)
        pc = L * (1 - pr["p_slip"]) + (1 - L) * pr["p_guess"]
        post = L * (1 - pr["p_slip"]) / pc if correct else L * pr["p_slip"] / (1 - pc)
        new = post + (1 - post) * pr["p_learn"]
        self.state[f"{concept}|{level}"] = round(new, 4)
        # A correct answer at a higher level is (weaker) evidence for the levels below it.
        if correct:
            for lower in LEVELS[:LEVELS.index(level)]:
                cur = self.p(concept, lower)
                self.state[f"{concept}|{lower}"] = round(cur + 0.5 * max(0.0, new - cur), 4)
        self.history.append({"c": concept, "l": level, "ok": bool(correct), "p": round(new, 3)})
        return new

    # summaries ---------------------------------------------------------
    def concept_mastery(self, concept: str) -> float:
        return sum(self.p(concept, lv) for lv in LEVELS) / len(LEVELS)

    def touched(self) -> set:
        return {k.split("|")[0] for k in self.state}

    def level_scores(self) -> dict:
        """Average P(known) per Bloom level over the concepts practised so far."""
        cs = self.touched()
        return {lv: (sum(self.p(c, lv) for c in cs) / len(cs) if cs else 0.0) for lv in LEVELS}

    def cognitive_level(self) -> str | None:
        """Highest Bloom level whose average mastery is at least READY."""
        best = None
        for lv, v in self.level_scores().items():
            if v >= READY:
                best = lv
            else:
                break
        return best

    # policy ------------------------------------------------------------
    def next_step(self, graph: ConceptGraph, grade: int) -> dict | None:
        """Choose the next (concept, level) and say why - the adaptive loop."""
        last = self.history[-1] if self.history else None
        if last:
            c, lv = last["c"], last["l"]
            if last["ok"] and self.p(c, lv) >= MASTERED and lv != LEVELS[-1]:
                up = LEVELS[LEVELS.index(lv) + 1]
                return {"concept": c, "level": up, "reason": "counter",
                        "why": f"You've got the {lv} level - now a deeper {up} question!"}
            if not last["ok"]:
                recent = [h for h in self.history[-3:] if h["c"] == c]
                weak = [pq for pq in graph.prereqs.get(c, []) if self.concept_mastery(pq) < READY]
                if len(recent) >= 2 and not any(h["ok"] for h in recent[-2:]) and weak:
                    pq = weak[0]
                    return {"concept": pq, "level": self._lowest_open(pq), "reason": "remediate",
                            "why": f"Let's first strengthen {graph.concepts[pq].label} - it helps with this one."}
                return {"concept": c, "level": lv, "reason": "retry",
                        "why": "Let's try one more at the same level."}
            if self._lowest_open(c) is not None and self.concept_mastery(c) < MASTERED:
                lv2 = self._lowest_open(c)
                return {"concept": c, "level": lv2, "reason": "continue", "why": f"Next: a {lv2} question."}
        ready = []
        for con in graph.for_grade(grade):
            if self.concept_mastery(con.id) >= MASTERED:
                continue
            pre_ok = all(self.concept_mastery(pq) >= READY or pq not in self.touched()
                         and graph.concepts[pq].grade < con.grade - 1
                         for pq in graph.prereqs.get(con.id, []))
            if pre_ok:
                ready.append(con)
        if not ready:
            return None
        # prefer concepts nearest the student's grade, least mastered first
        ready.sort(key=lambda c: (abs(grade - c.grade), self.concept_mastery(c.id)))
        con = ready[0]
        return {"concept": con.id, "level": self._lowest_open(con.id) or LEVELS[0], "reason": "new",
                "why": f"New topic: {con.label}."}

    def _lowest_open(self, concept: str) -> str | None:
        for lv in LEVELS:
            if self.p(concept, lv) < MASTERED:
                return lv
        return None
