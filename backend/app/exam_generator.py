from collections import Counter, deque
from typing import Any


def _value(value: Any) -> str | None:
    return getattr(value, "value", value)


def _add_edge(
    graph: dict[str, dict[str, int]],
    start: str,
    end: str,
    capacity: int,
) -> None:
    graph.setdefault(start, {})
    graph.setdefault(end, {})
    graph[start][end] = capacity
    graph[end].setdefault(start, 0)


def _maximum_assignable(
    questions: list[Any],
    bloom_quota: dict[Any, int],
    difficulty_quota: dict[Any, int],
) -> int:
    blooms = {
        _value(key): count
        for key, count in bloom_quota.items()
        if count > 0
    }
    difficulties = {
        _value(key): count
        for key, count in difficulty_quota.items()
        if count > 0
    }

    cell_counts = Counter(
        (_value(question.bloom), _value(question.difficulty))
        for question in questions
        if _value(question.bloom) in blooms
        and _value(question.difficulty) in difficulties
    )

    source = "source"
    sink = "sink"
    graph: dict[str, dict[str, int]] = {}
    graph.setdefault(source, {})
    graph.setdefault(sink, {})

    for bloom, quota in blooms.items():
        _add_edge(graph, source, f"bloom:{bloom}", quota)

    for (bloom, difficulty), available in cell_counts.items():
        _add_edge(
            graph,
            f"bloom:{bloom}",
            f"difficulty:{difficulty}",
            available,
        )

    for difficulty, quota in difficulties.items():
        _add_edge(graph, f"difficulty:{difficulty}", sink, quota)

    flow = 0

    while True:
        parent: dict[str, str | None] = {source: None}
        queue = deque([source])

        while queue and sink not in parent:
            current = queue.popleft()

            for neighbor, capacity in graph[current].items():
                if capacity > 0 and neighbor not in parent:
                    parent[neighbor] = current
                    queue.append(neighbor)

        if sink not in parent:
            break

        path_capacity = float("inf")
        node = sink

        while parent[node] is not None:
            previous = parent[node]
            path_capacity = min(path_capacity, graph[previous][node])
            node = previous

        node = sink

        while parent[node] is not None:
            previous = parent[node]
            graph[previous][node] -= int(path_capacity)
            graph[node][previous] += int(path_capacity)
            node = previous

        flow += int(path_capacity)

    return flow


def check_exam_inventory(questions: list[Any], request: Any) -> dict[str, Any]:
    mcq = [
        question
        for question in questions
        if question.question_type == "MULTIPLE_CHOICE"
    ]
    essay = [
        question
        for question in questions
        if question.question_type == "ESSAY"
    ]

    mcq_assignable = _maximum_assignable(
        mcq,
        request.mcq_bloom,
        request.mcq_difficulty,
    )
    essay_assignable = _maximum_assignable(
        essay,
        request.essay_bloom,
        request.essay_difficulty,
    )

    return {
        "feasible": (
            mcq_assignable == request.mcq_count
            and essay_assignable == request.essay_count
        ),
        "mcq_requested": request.mcq_count,
        "mcq_assignable": mcq_assignable,
        "essay_requested": request.essay_count,
        "essay_assignable": essay_assignable,
    }


def assign_cell_counts(
    questions: list[Any],
    bloom_quota: dict[Any, int],
    difficulty_quota: dict[Any, int],
) -> dict[tuple[str, str], int] | None:
    """Return a feasible Bloom × difficulty allocation, or None."""
    blooms = {_value(key): count for key, count in bloom_quota.items() if count > 0}
    difficulties = {
        _value(key): count for key, count in difficulty_quota.items() if count > 0
    }
    cell_counts = Counter(
        (_value(question.bloom), _value(question.difficulty))
        for question in questions
        if _value(question.bloom) in blooms
        and _value(question.difficulty) in difficulties
    )

    source, sink = "source", "sink"
    graph: dict[str, dict[str, int]] = {}
    graph.setdefault(source, {})
    graph.setdefault(sink, {})
    for bloom, quota in blooms.items():
        _add_edge(graph, source, f"bloom:{bloom}", quota)
    for (bloom, difficulty), available in cell_counts.items():
        _add_edge(graph, f"bloom:{bloom}", f"difficulty:{difficulty}", available)
    for difficulty, quota in difficulties.items():
        _add_edge(graph, f"difficulty:{difficulty}", sink, quota)

    required = sum(blooms.values())
    flow = 0
    while True:
        parent: dict[str, str | None] = {source: None}
        queue = deque([source])
        while queue and sink not in parent:
            current = queue.popleft()
            for neighbor, capacity in graph[current].items():
                if capacity > 0 and neighbor not in parent:
                    parent[neighbor] = current
                    queue.append(neighbor)
        if sink not in parent:
            break

        amount = float("inf")
        node = sink
        while parent[node] is not None:
            previous = parent[node]
            amount = min(amount, graph[previous][node])
            node = previous
        node = sink
        while parent[node] is not None:
            previous = parent[node]
            graph[previous][node] -= int(amount)
            graph[node][previous] += int(amount)
            node = previous
        flow += int(amount)

    if flow != required:
        return None

    return {
        (bloom, difficulty): cell_counts[(bloom, difficulty)]
        - graph[f"bloom:{bloom}"][f"difficulty:{difficulty}"]
        for bloom, difficulty in cell_counts
        if cell_counts[(bloom, difficulty)]
        - graph[f"bloom:{bloom}"][f"difficulty:{difficulty}"]
    }
