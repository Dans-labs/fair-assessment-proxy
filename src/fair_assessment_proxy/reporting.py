CELLS = (
    "f1",
    "f2",
    "f3",
    "f4",
    "a1",
    "a1_1",
    "a1_2",
    "a2",
    "i1",
    "i2",
    "i3",
    "r1",
    "r1_1",
    "r1_2",
    "r1_3",
)

PRINCIPLE_CELLS = {
    "f": ("f1", "f2", "f3", "f4"),
    "a": ("a1", "a1_1", "a1_2", "a2"),
    "i": ("i1", "i2", "i3"),
    "r": ("r1", "r1_1", "r1_2", "r1_3"),
}

DERIVED = {"a1", "r1"}
# F-UJI tests A1 and R1 directly; other assessors only test their refinements.
MEASURES_PARENTS = {"fuji", "offline"}
PARENTS = {
    "a1": ("a1_1", "a1_2"),
    "r1": ("r1_1", "r1_2", "r1_3"),
}
POINTS = {"pass": 100.0, "partial": 50.0, "fail": 0.0}
OUTCOMES = {*POINTS, "indeterminate", "error", "not_applicable", "unavailable"}
_RAW_MISSING = object()


def outcome_value(value):
    value = getattr(value, "value", value)
    return value if value in POINTS else "indeterminate"


def derived_for(row):
    return set() if row.assessor in MEASURES_PARENTS else DERIVED


def cells_for(row):
    cells = {cell: outcome_value(getattr(row, cell)) for cell in CELLS}

    for parent in derived_for(row):
        cells[parent] = combine([cells[cell] for cell in PARENTS[parent]])

    return cells


def scores_for(cells, derived):
    scores = {}
    scored = {}

    for principle, members in PRINCIPLE_CELLS.items():
        points = [
            POINTS[cells[cell]]
            for cell in members
            if cell not in derived and cells[cell] != "indeterminate"
        ]
        scores[principle] = round(sum(points) / len(points), 1) if points else None
        scored[principle] = len(points)

    available = [score for score in scores.values() if score is not None]
    scores["overall"] = (
        round(sum(available) / len(available), 1) if available else None
    )
    scored["overall"] = sum(scored.values())

    return scores, scored


def combine(outcomes):
    measured = [outcome for outcome in outcomes if outcome != "indeterminate"]

    if not measured:
        return "indeterminate"
    if all(outcome == "pass" for outcome in measured):
        return "pass"
    if any(outcome == "fail" for outcome in measured):
        return "fail"
    return "partial"


def serialize_guidance(entry):
    result = {"assessor": entry["assessor"]}
    for field in ("cell", "test", "description", "message"):
        value = entry.get(field)
        result[field] = value if isinstance(value, str) else None

    outcome = entry.get("outcome")
    result["outcome"] = (
        outcome
        if isinstance(outcome, str) and outcome in OUTCOMES
        else "indeterminate"
    )
    guidance = entry.get("guidance")
    if isinstance(guidance, str):
        guidance = [guidance]
    result["guidance"] = [
        text
        for text in (guidance if isinstance(guidance, list) else [])
        if isinstance(text, str) and text
    ]
    return result


def serialize_result(row, raw=_RAW_MISSING, *, guidance=None, assessor_scores=None):
    cells = cells_for(row)
    derived = derived_for(row)
    scores, scored = scores_for(cells, derived)
    score_method = "cell_average"
    if assessor_scores:
        scores, score_method = assessor_scores, "assessor"
    result = {
        "assessor": row.assessor,
        "status": "completed",
        "assessor_version": row.assessor_version,
        "assessed_at": row.timestamp,
        "profile_ref": None,
        "error": None,
        "cells": cells,
        "scores": scores,
        "score_method": score_method,
        "scored": scored,
        "derived": sorted(derived),
        "unmapped": [],
        "guidance": guidance or [],
    }

    if raw is not _RAW_MISSING:
        result["raw"] = raw

    return result
