from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import transaction_scope
from app.models.student import Student, StudentSettings


def get_local_student(db: Session) -> Student | None:
    return db.execute(select(Student).limit(1)).scalar_one_or_none()


def create_local_student(db: Session, display_name: str) -> Student:
    with transaction_scope(db):
        student = Student(display_name=display_name, is_active=True)
        db.add(student)
        db.flush()
        settings = StudentSettings(student_id=student.id)
        db.add(settings)
    db.refresh(student)
    return student


def update_local_student(
    db: Session,
    student: Student,
    display_name: str | None = None,
    is_active: bool | None = None,
) -> Student:
    with transaction_scope(db):
        if display_name is not None:
            student.display_name = display_name
        if is_active is not None:
            student.is_active = is_active
    db.refresh(student)
    return student


def get_or_create_settings(db: Session, student: Student) -> StudentSettings:
    settings = db.execute(
        select(StudentSettings).where(StudentSettings.student_id == student.id)
    ).scalar_one_or_none()
    if settings is None:
        with transaction_scope(db):
            settings = StudentSettings(student_id=student.id)
            db.add(settings)
        db.refresh(settings)
    return settings


def update_settings(db: Session, settings: StudentSettings, updates: dict) -> StudentSettings:
    with transaction_scope(db):
        for key, value in updates.items():
            setattr(settings, key, value)
    db.refresh(settings)
    return settings


def reset_settings(db: Session, settings: StudentSettings) -> StudentSettings:
    with transaction_scope(db):
        settings.theme = "system"
        settings.preferred_explanation_style = "balanced"
        settings.preferred_difficulty = "beginner"
        settings.preferred_language = "python"
        settings.workspace_dir = None
        settings.backup_dir = None
    db.refresh(settings)
    return settings
