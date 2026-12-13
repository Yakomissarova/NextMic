"""Детерминированный выбор из снимка текущей сессии."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from uuid import UUID


@dataclass
class Candidate:
    position: int
    answers: dict[UUID, str] = field(default_factory=dict)


def choose(
    candidates: Mapping[UUID, Candidate],
    credits: Mapping[UUID, int],
    limit: int,
    last_skipped: UUID | None = None,
) -> tuple[UUID, list[UUID]] | None:
    if limit < 1:
        raise ValueError("Invalid performer limit")
    ranked = []
    for request_id, candidate in candidates.items():
        singers = sorted(
            (pid for pid, answer in candidate.answers.items() if answer == "SING"),
            key=lambda pid: (credits.get(pid, 0), pid),
        )[:limit]
        if not singers:
            continue
        support = sum(
            1 if vote in ("SING", "LISTEN") else -1 for vote in candidate.answers.values()
        )
        priority = (
            request_id == last_skipped,
            credits.get(singers[0], 0),
            -support,
            candidate.position,
            request_id,
        )
        ranked.append((priority, request_id, singers))
    if not ranked:
        return None
    _, winner, performers = min(ranked)
    return winner, performers
