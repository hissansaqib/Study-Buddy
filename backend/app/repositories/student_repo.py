from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models.student import Student, StudentSettings


def get_local_student(db: Session) -> Student | None:
    return db.execute(select(Student).limit(1)).scalar_one_or_none()


def create_local_student(db: Session, display_name: str) -> Student:
    student = Student(display_name=display_name, is_active=True)
    db.add(student)
    db.flush()
    settings = StudentSettings(student_id=student.id)
    db.add(settings)
    db.commit()
    db.refresh(student)
    return student


def update_local_student(
    db: Session,
    student: Student,
    display_name: str | None = None,
    is_active: bool | None = None,
) -> Student:
    if display_name is not None:
        student.display_name = display_name
    if is_active is not None:
        student.is_active = is_active
    db.commit()
    db.refresh(student)
    return student


def get_or_create_settings(db: Session, student: Student) -> StudentSettings:
    settings = db.execute(
        select(StudentSettings).where(StudentSettings.student_id == student.id)
    ).scalar_one_or_none()
    if settings is None:
        settings = StudentSettings(student_id=student.id)
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings


def update_settings(db: Session, settings: StudentSettings, updates: dict) -> StudentSettings:
    for key, value in updates.items():
        setattr(settings, key, value)
    db.commit()
    db.refresh(settings)
    return settings
