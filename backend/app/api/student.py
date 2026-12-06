from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.repositories.student_repo import (
    create_local_student,
    get_local_student,
    update_local_student,
)
from app.schemas.student import StudentCreate, StudentResponse, StudentUpdate

router = APIRouter(prefix="/api/student", tags=["student"])


@router.get("", response_model=StudentResponse)
def read_student(db: Session = Depends(get_db)) -> StudentResponse:
    student = get_local_student(db)
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Local student profile not found.")
    return StudentResponse.model_validate(student)


@router.post("", response_model=StudentResponse, status_code=status.HTTP_201_CREATED)
def create_student(payload: StudentCreate, db: Session = Depends(get_db)) -> StudentResponse:
    existing = get_local_student(db)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Local student profile already exists.",
        )
    student = create_local_student(db, display_name=payload.display_name)
    return StudentResponse.model_validate(student)


@router.patch("", response_model=StudentResponse)
def patch_student(payload: StudentUpdate, db: Session = Depends(get_db)) -> StudentResponse:
    student = get_local_student(db)
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Local student profile not found.")
    updated = update_local_student(
        db,
        student,
        display_name=payload.display_name,
        is_active=payload.is_active,
    )
    return StudentResponse.model_validate(updated)
