from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.learning_event import (
    LearningEventCreate,
    LearningEventRecordResponse,
    LearningEventResponse,
)
from app.services.learning_event_service import (
    EventConflictError,
    EventValidationError,
    StudentNotFoundError,
    list_learning_events,
    record_learning_event,
)

router = APIRouter(prefix="/api/learning-events", tags=["learning-events"])


@router.post("", response_model=LearningEventRecordResponse, status_code=status.HTTP_201_CREATED)
def post_learning_event(
    payload: LearningEventCreate,
    response: Response,
    db: Session = Depends(get_db),
) -> LearningEventRecordResponse:
    try:
        outcome, event = record_learning_event(db, payload)
    except StudentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except EventConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except EventValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    if outcome == "replayed":
        response.status_code = status.HTTP_200_OK
    return LearningEventRecordResponse(status=outcome, event=event)


@router.get("", response_model=list[LearningEventResponse])
def get_learning_events(
    event_type: str | None = Query(default=None),
    topic_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[LearningEventResponse]:
    return list_learning_events(
        db,
        event_type=event_type,
        topic_id=topic_id,
        limit=limit,
        offset=offset,
    )
