from fractions import Fraction
from math import ceil
from typing import Mapping


def max_shared_questions(total: int, min_difference: Fraction = Fraction(4, 5)) -> int:
    """Return the largest shared count that is strictly below the limit.

    The ratio is represented as a Fraction so boundary cases such as 8/40
    cannot be rounded into an invalid result.
    """
    if total < 0:
        raise ValueError("total must be non-negative")
    if not 0 <= min_difference <= 1:
        raise ValueError("min_difference must be between zero and one")
    limit = (1 - min_difference) * total
    return max(0, ceil(limit) - 1)


def overlap_budgets(total: int, same_shift_limit: int) -> dict[str, int]:
    """Compute same-shift overlap caps by tier, bounded by the 80% rule."""
    if same_shift_limit < 0:
        raise ValueError("same_shift_limit must be non-negative")
    maximum = max_shared_questions(total)
    return {
        "total": min(same_shift_limit, maximum),
        "EASY": min(same_shift_limit, maximum),
        "MEDIUM": min(same_shift_limit // 2, maximum),
        "HARD": 0,
        "ESSAY": 0,
    }


def largest_remainder(total: int, ratios: Mapping[str, Fraction | int | float]) -> dict[str, int]:
    """Convert non-negative weights to integer counts summing to ``total``.

    Ties are resolved by key order for repeatable output.
    """
    if total < 0:
        raise ValueError("total must be non-negative")
    keys = sorted(ratios)
    weights = {key: Fraction(str(ratios[key])) for key in keys}
    if any(value < 0 for value in weights.values()):
        raise ValueError("ratios must be non-negative")
    weight_sum = sum(weights.values(), Fraction(0))
    if total and weight_sum == 0:
        raise ValueError("at least one ratio must be positive")
    if not keys:
        if total:
            raise ValueError("ratios must not be empty")
        return {}
    exact = {key: Fraction(total) * weights[key] / weight_sum for key in keys}
    result = {key: exact[key].numerator // exact[key].denominator for key in keys}
    remainder = total - sum(result.values())
    order = sorted(keys, key=lambda key: (-(exact[key] - result[key]), key))
    for key in order[:remainder]:
        result[key] += 1
    return result
