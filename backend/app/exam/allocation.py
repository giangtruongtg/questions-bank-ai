from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Mapping


@dataclass(frozen=True, order=True)
class Cell:
    chapter: str
    bloom: str
    difficulty: str


@dataclass(frozen=True)
class AllocationRequest:
    total: int
    candidates_by_cell: Mapping[Cell, tuple[str, ...]]
    chapter_quota: Mapping[str, int] | None = None
    bloom_quota: Mapping[str, int] | None = None
    difficulty_quota: Mapping[str, int] | None = None
    locks: Mapping[Cell, int] = field(default_factory=dict)
    planned_variants: int = 1
    share_budget: Mapping[str, int] = field(default_factory=dict)
    seed: int = 0
    time_limit_seconds: float = 5.0


@dataclass(frozen=True)
class AllocationResult:
    status: str
    cells: Mapping[Cell, int]
    shortages: tuple[dict, ...] = ()


def _cap_for_cell(cell: Cell, available: int, request: AllocationRequest) -> int:
    """Optimistic per-cell cap for a planned set of variants."""
    tier = cell.difficulty
    if tier == "ESSAY":
        tier = "ESSAY"
    shared = max(0, int(request.share_budget.get(tier, 0)))
    variants = max(1, request.planned_variants)
    low, high = 0, available
    while low < high:
        candidate = (low + high + 1) // 2
        required = sum(max(0, candidate - shared * index) for index in range(variants))
        if required <= available:
            low = candidate
        else:
            high = candidate - 1
    return low


def _dimension_probabilities(
    quota: Mapping[str, int] | None,
    values: tuple[str, ...],
    total: int,
) -> dict[str, Fraction]:
    if quota is None:
        if not values:
            return {}
        return {value: Fraction(1, len(values)) for value in values}
    if any(value < 0 for value in quota.values()) or sum(quota.values()) != total:
        raise ValueError("Each quota must be non-negative and sum to total")
    if total == 0:
        return {value: Fraction(0) for value in values}
    return {value: Fraction(quota.get(value, 0), total) for value in values}


def allocate_cells(request: AllocationRequest) -> AllocationResult:
    """Allocate a blueprint against candidates without touching the database.

    Candidate keys are global identities (for example clone-group keys), so a
    key that appears under more than one cell can only be assigned once.
    """
    if request.total < 0 or request.planned_variants < 1:
        raise ValueError("total must be non-negative and planned_variants at least one")
    if request.total == 0:
        return AllocationResult("OPTIMAL", {})

    normalized = {
        cell: tuple(sorted(set(keys)))
        for cell, keys in request.candidates_by_cell.items()
    }
    universe = sorted(set(normalized) | set(request.locks))
    available_by_cell = {cell: len(normalized.get(cell, ())) for cell in universe}
    caps = {
        cell: _cap_for_cell(
            cell,
            available_by_cell[cell],
            request,
        )
        for cell in universe
    }
    shortages = []
    for cell, count in request.locks.items():
        if count < 0:
            shortages.append({"cell": cell, "requested": count, "available": caps.get(cell, 0), "reason": "negative_lock"})
        elif count > caps.get(cell, 0):
            shortages.append({"cell": cell, "requested": count, "available": caps.get(cell, 0), "reason": "lock_exceeds_capacity"})
    if shortages:
        return AllocationResult("INFEASIBLE", {}, tuple(shortages))

    try:
        from ortools.sat.python import cp_model
    except ImportError as exc:  # pragma: no cover - depends on deployment extras
        raise RuntimeError("Install ortools to allocate exam matrices") from exc

    model = cp_model.CpModel()
    values_by_cell: dict[Cell, list[object]] = {cell: [] for cell in universe}
    values_by_key: dict[str, list[object]] = {}
    for cell in universe:
        for key in normalized.get(cell, ()):
            var = model.NewBoolVar(f"key_{len(values_by_key)}_{len(values_by_cell[cell])}")
            values_by_cell[cell].append(var)
            values_by_key.setdefault(key, []).append(var)
    for vars_for_key in values_by_key.values():
        model.Add(sum(vars_for_key) <= 1)

    counts = {}
    for index, cell in enumerate(universe):
        count = model.NewIntVar(0, caps[cell], f"count_{index}")
        model.Add(count == sum(values_by_cell[cell]))
        if cell in request.locks:
            model.Add(count == request.locks[cell])
        counts[cell] = count
    model.Add(sum(counts.values()) == request.total)

    for name, quota, attr in (
        ("chapter", request.chapter_quota, "chapter"),
        ("bloom", request.bloom_quota, "bloom"),
        ("difficulty", request.difficulty_quota, "difficulty"),
    ):
        if quota is None:
            continue
        if any(value < 0 for value in quota.values()) or sum(quota.values()) != request.total:
            raise ValueError(f"{name} quota must be non-negative and sum to total")
        for value, target in quota.items():
            model.Add(sum(counts[cell] for cell in universe if getattr(cell, attr) == value) == target)

    active_chapters = tuple(sorted({cell.chapter for cell in universe if caps[cell] > 0}))
    active_blooms = tuple(sorted({cell.bloom for cell in universe if caps[cell] > 0}))
    active_difficulties = tuple(sorted({cell.difficulty for cell in universe if caps[cell] > 0}))
    probabilities = (
        _dimension_probabilities(request.chapter_quota, active_chapters, request.total),
        _dimension_probabilities(request.bloom_quota, active_blooms, request.total),
        _dimension_probabilities(request.difficulty_quota, active_difficulties, request.total),
    )
    deviation_vars = []
    for index, cell in enumerate(universe):
        target = (
            Fraction(request.total)
            * probabilities[0].get(cell.chapter, Fraction(0))
            * probabilities[1].get(cell.bloom, Fraction(0))
            * probabilities[2].get(cell.difficulty, Fraction(0))
        )
        target_scaled = round(target * 1000)
        deviation = model.NewIntVar(0, request.total * 1000 + 1000, f"deviation_{index}")
        model.AddAbsEquality(deviation, counts[cell] * 1000 - target_scaled)
        deviation_vars.append(deviation)
    model.Minimize(sum(deviation_vars))

    solver = cp_model.CpSolver()
    solver.parameters.random_seed = request.seed
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = request.time_limit_seconds
    status = solver.Solve(model)
    status_name = solver.StatusName(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return AllocationResult("INFEASIBLE" if status == cp_model.INFEASIBLE else status_name, {})
    result = {
        cell: solver.Value(counts[cell])
        for cell in universe
        if caps[cell] > 0 or cell in request.locks
    }
    return AllocationResult(status_name, result)
