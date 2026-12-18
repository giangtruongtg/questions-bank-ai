from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Iterable
from typing import Any

from bs4 import BeautifulSoup


def _clean(value: str) -> str:
    text = BeautifulSoup(value or "", "html.parser").get_text(" ")
    text = re.sub(r"[`*_#~]", " ", text)
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def normalized_content(question: Any) -> str:
    parts = [_clean(getattr(question, "content", ""))]
    options = getattr(question, "options", None) or []
    if options:
        # Sort option text so relabeling/reordering A-D does not change identity.
        parts.extend(sorted(_clean(getattr(option, "content", "")) for option in options))
    return "\n".join(parts)


def content_hash(question: Any) -> str:
    return hashlib.sha256(normalized_content(question).encode("utf-8")).hexdigest()


def overlap_keys(questions: Iterable[Any]) -> dict[int, str]:
    """Build stable overlap keys from persisted clone groups, parent links and hashes.

    This function deliberately does not infer semantic similarity. Similarity
    matches require a calibrated threshold and explicit persisted grouping.
    """
    items = list(questions)
    parent = {int(item.id): int(item.id) for item in items}

    def find(value: int) -> int:
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    def union(left: int, right: int) -> None:
        a, b = find(left), find(right)
        if a != b:
            parent[max(a, b)] = min(a, b)

    by_hash: dict[str, int] = {}
    by_group: dict[str, int] = {}
    ids = set(parent)
    for item in items:
        item_id = int(item.id)
        hash_value = getattr(item, "content_hash", None) or content_hash(item)
        if hash_value in by_hash:
            union(item_id, by_hash[hash_value])
        else:
            by_hash[hash_value] = item_id
        group_id = getattr(item, "clone_group_id", None)
        if group_id:
            if group_id in by_group:
                union(item_id, by_group[group_id])
            else:
                by_group[group_id] = item_id
        based_on_id = getattr(item, "based_on_id", None)
        if based_on_id is not None and int(based_on_id) in ids:
            union(item_id, int(based_on_id))

    members: dict[int, list[Any]] = {}
    for item in items:
        members.setdefault(find(int(item.id)), []).append(item)

    result: dict[int, str] = {}
    for root, group in members.items():
        if len(group) == 1:
            item = group[0]
            result[int(item.id)] = f"q{int(item.id)}"
            continue
        persisted = sorted({str(item.clone_group_id) for item in group if getattr(item, "clone_group_id", None)})
        if persisted:
            key = f"g:{persisted[0]}"
        else:
            hashes = {getattr(item, "content_hash", None) or content_hash(item) for item in group}
            if len(hashes) == 1:
                key = f"h:{next(iter(hashes))}"
            else:
                key = f"g:{root}"
        for item in group:
            result[int(item.id)] = key
    return result
