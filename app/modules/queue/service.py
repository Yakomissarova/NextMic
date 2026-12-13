from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.queue.models import Assignment, HistoryEvent, HistoryPerformer
from app.modules.queue.schemas import Event, QueueItem
from app.modules.queue.selection import Candidate, choose
from app.modules.sessions.access import lock_request, next_position, session_for_member
from app.modules.sessions.models import KaraokeSession, SongAnswer, SongRequest


@contextmanager
def _command(db: Session, session_id: UUID, user_id: UUID) -> Iterator[KaraokeSession]:
    try:
        with db.begin():
            room = session_for_member(db, session_id, user_id, write=True, host=True)
            if room.state != "RUNNING":
                raise HTTPException(409, "Session is not running")
            yield room
    except IntegrityError as error:
        constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
        if constraint in {"one_active_request_per_session", "one_completion_per_request"}:
            raise HTTPException(409, "Performance conflict") from error
        raise


def _item(request: SongRequest, performers: list[UUID]) -> QueueItem:
    return QueueItem(
        request_id=request.id,
        song=request.song,
        state=request.state,
        position=request.position,
        performer_ids=sorted(performers),
    )


def queue(db: Session, session_id: UUID, user_id: UUID) -> list[QueueItem]:
    with db.begin():
        session_for_member(db, session_id, user_id, write=False)
        assignments = defaultdict(list)
        for rid, pid in db.execute(
            select(Assignment.request_id, Assignment.participant_id).where(
                Assignment.session_id == session_id
            )
        ):
            assignments[rid].append(pid)
        requests = db.scalars(
            select(SongRequest)
            .where(
                SongRequest.session_id == session_id,
                ~SongRequest.withdrawn,
                SongRequest.state != "COMPLETED",
            )
            .order_by(SongRequest.state == "QUEUED", SongRequest.position)
            .execution_options(populate_existing=True)
        )
        return [_item(row, assignments[row.id]) for row in requests]


def history(db: Session, session_id: UUID, user_id: UUID) -> list[Event]:
    with db.begin():
        session_for_member(db, session_id, user_id, write=False)
        events: dict[UUID, Event] = {}
        rows = db.execute(
            select(HistoryEvent, HistoryPerformer.participant_id, HistoryPerformer.refused)
            .join(HistoryPerformer)
            .where(HistoryEvent.session_id == session_id)
            .order_by(HistoryEvent.sequence, HistoryPerformer.participant_id)
        )
        for event, pid, refused in rows:
            if event.id not in events:
                events[event.id] = Event(
                    id=event.id,
                    request_id=event.request_id,
                    song=event.song,
                    event_type=event.event_type,
                    occurred_at=event.occurred_at,
                    performer_ids=[],
                    refused_ids=[],
                )
            events[event.id].performer_ids.append(pid)
            if refused:
                events[event.id].refused_ids.append(pid)
        return list(events.values())


def _select_next(db: Session, room: KaraokeSession) -> tuple[UUID, list[UUID]]:
    active = db.scalar(
        select(SongRequest.id).where(
            SongRequest.session_id == room.id, SongRequest.state.in_(("CALLED", "SINGING"))
        )
    )
    if active is not None:
        raise HTTPException(409, "Performance already active")

    # Составные FK ответов гарантируют принадлежность участника и заявки сессии.
    rows = db.execute(
        select(SongRequest.id, SongRequest.position, SongAnswer.participant_id, SongAnswer.choice)
        .join(SongAnswer)
        .where(
            SongRequest.session_id == room.id, SongRequest.state == "QUEUED", ~SongRequest.withdrawn
        )
    )
    candidates: dict[UUID, Candidate] = {}
    for rid, position, pid, choice in rows:
        candidates.setdefault(rid, Candidate(position)).answers[pid] = choice

    credits = dict(
        db.execute(
            select(HistoryPerformer.participant_id, func.count())
            .join(HistoryEvent)
            .where(HistoryEvent.session_id == room.id, HistoryEvent.event_type == "COMPLETED")
            .group_by(HistoryPerformer.participant_id)
        ).all()
    )
    last = db.execute(
        select(HistoryEvent.request_id, HistoryEvent.event_type)
        .where(HistoryEvent.session_id == room.id)
        .order_by(HistoryEvent.sequence.desc())
        .limit(1)
    ).first()
    skipped = last.request_id if last and last.event_type == "SKIPPED" else None
    result = choose(candidates, credits, room.max_performers, skipped)
    if result is None:
        raise HTTPException(409, "No eligible request")
    return result


def call_next(db: Session, session_id: UUID, user_id: UUID) -> QueueItem:
    with _command(db, session_id, user_id) as room:
        rid, performers = _select_next(db, room)
        request = lock_request(db, session_id, rid)
        if request.withdrawn or request.state != "QUEUED":
            raise HTTPException(409, "Request unavailable")
        request.state = "CALLED"
        db.add_all(
            Assignment(session_id=session_id, request_id=rid, participant_id=pid)
            for pid in performers
        )
        return _item(request, performers)


def _record(db: Session, request: SongRequest, performers: list[UUID], refused: set[UUID]) -> None:
    event = HistoryEvent(
        session_id=request.session_id,
        request_id=request.id,
        song=request.song,
        event_type="SKIPPED" if refused else "COMPLETED",
    )
    db.add(event)
    db.flush()
    db.add_all(
        HistoryPerformer(
            session_id=request.session_id,
            history_event_id=event.id,
            participant_id=pid,
            refused=pid in refused,
        )
        for pid in performers
    )
    db.flush()


def transition(
    db: Session,
    session_id: UUID,
    user_id: UUID,
    request_id: UUID,
    action: Literal["start", "complete", "skip"],
    refused_ids: tuple[UUID, ...] = (),
) -> QueueItem:
    with _command(db, session_id, user_id) as room:
        request = lock_request(db, session_id, request_id)
        required = {"start": "CALLED", "skip": "CALLED", "complete": "SINGING"}[action]
        if request.withdrawn or request.state != required:
            raise HTTPException(409, "Invalid transition")
        assigned = (Assignment.session_id == session_id, Assignment.request_id == request_id)
        performers = list(db.scalars(select(Assignment.participant_id).where(*assigned)))
        if not 1 <= len(performers) <= room.max_performers:
            raise HTTPException(409, "Invalid assignment")
        if action == "start":
            request.state = "SINGING"
            return _item(request, performers)

        refused = set(refused_ids)
        if action == "skip":
            if not refused or len(refused) != len(refused_ids) or not refused.issubset(performers):
                raise HTTPException(422, "Expected assigned participants")
            request.position = next_position(db, session_id)
            request.state = "QUEUED"
        else:
            if refused:
                raise HTTPException(422, "Unexpected refusals")
            request.state = "COMPLETED"

        _record(db, request, performers, refused)
        db.execute(delete(Assignment).where(*assigned))
        return _item(request, [] if refused else performers)
