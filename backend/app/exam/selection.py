from __future__ import annotations

import random
from dataclasses import dataclass
from fractions import Fraction
from typing import Mapping

from app.exam.allocation import Cell
from app.exam.rules import max_shared_questions


@dataclass(frozen=True)
class Candidate:
    id: int
    overlap_key: str
    question_type: str
    cell: Cell
    exposure: int = 0

    @property
    def tier(self) -> str:
        return "ESSAY" if self.question_type == "ESSAY" else self.cell.difficulty


@dataclass(frozen=True)
class ExistingExam:
    scope: str
    keys: Mapping[str, str]
    total: int
    min_difference_ratio: Fraction = Fraction(4, 5)
    essay_overlap_limit: int = 0


@dataclass(frozen=True)
class SelectionResult:
    status: str
    question_ids: tuple[int, ...] = ()


def _overlap_tier(current: str, previous: str) -> str:
    if current == "ESSAY" or previous == "ESSAY":
        return "ESSAY"
    rank = {"EASY": 1, "MEDIUM": 2, "HARD": 3}
    return max((current, previous), key=lambda value: rank.get(value, 2))


def select_questions(
    needs: Mapping[tuple[str, Cell], int],
    candidates: list[Candidate],
    existing: list[ExistingExam],
    budgets: Mapping[str, Mapping[str, int]],
    seed: int,
    time_limit_seconds: float = 5.0,
    min_difference_ratio: Fraction = Fraction(4, 5),
) -> SelectionResult:
    """Select one complete variant while honoring cell, clone and overlap caps."""
    try:
        from ortools.sat.python import cp_model
    except ImportError as exc:  # pragma: no cover - deployment dependency
        raise RuntimeError("Install ortools to select exam questions") from exc

    model = cp_model.CpModel()
    ordered = sorted(candidates, key=lambda item: (item.question_type, item.cell, item.id))
    choose = {item.id: model.NewBoolVar(f"q_{item.id}") for item in ordered}
    for (question_type, cell), count in needs.items():
        pool = [choose[item.id] for item in ordered if item.question_type == question_type and item.cell == cell]
        model.Add(sum(pool) == count)
    by_key: dict[str, list[object]] = {}
    for item in ordered:
        by_key.setdefault(item.overlap_key, []).append(choose[item.id])
    for vars_for_key in by_key.values():
        model.Add(sum(vars_for_key) <= 1)

    for exam_index, exam in enumerate(existing):
        scope_budget = budgets.get(exam.scope)
        if scope_budget is None:
            continue
        pair_maximum = max_shared_questions(
            min(sum(needs.values()), exam.total),
            max(min_difference_ratio, exam.min_difference_ratio),
        )
        essay_cap = min(
            int(budgets.get(exam.scope, {}).get("ESSAY", 0)),
            exam.essay_overlap_limit,
        )
        if exam.scope == "SAME_SHIFT":
            total_budget = min(int(scope_budget.get("total", 0)), pair_maximum)
            tier_budget = {
                "EASY": min(int(scope_budget.get("EASY", 0)), pair_maximum),
                "MEDIUM": min(int(scope_budget.get("MEDIUM", 0)), pair_maximum),
                "HARD": 0,
                "ESSAY": essay_cap,
            }
        elif exam.scope == "OTHER":
            total_budget = min(int(scope_budget.get("total", pair_maximum)), pair_maximum)
            tier_budget = {
                "EASY": pair_maximum,
                "MEDIUM": pair_maximum,
                # The cooldown filter blocks hard questions while they are in
                # cooldown. Once eligible again, the normal total cap applies.
                "HARD": pair_maximum,
                "ESSAY": essay_cap,
            }
        else:
            total_budget = min(int(scope_budget.get("total", pair_maximum)), pair_maximum)
            tier_budget = {
                "EASY": pair_maximum,
                "MEDIUM": pair_maximum,
                "HARD": 0,
                "ESSAY": essay_cap,
            }
        shared_candidates = [item for item in ordered if item.overlap_key in exam.keys]
        model.Add(sum(choose[item.id] for item in shared_candidates) <= total_budget)
        tiers = {item.tier for item in shared_candidates} | set(tier_budget)
        for tier in tiers:
            if tier == "total":
                continue
            model.Add(sum(
                choose[item.id] for item in shared_candidates
                if _overlap_tier(item.tier, exam.keys[item.overlap_key]) == tier
            ) <= int(tier_budget.get(tier, 0)))

    rng = random.Random(seed)
    weights = {item.id: 1000 - 20 * min(max(0, item.exposure), 40) + rng.randint(0, 9) for item in ordered}
    model.Maximize(sum(weights[item.id] * choose[item.id] for item in ordered))
    solver = cp_model.CpSolver()
    # OR-Tools SatParameters.random_seed is a signed 32-bit integer.
    solver.parameters.random_seed = int(seed) % (2**31 - 1)
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = time_limit_seconds
    status = solver.Solve(model)
    name = solver.StatusName(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return SelectionResult(name)
    return SelectionResult(name, tuple(item.id for item in ordered if solver.Value(choose[item.id])))
