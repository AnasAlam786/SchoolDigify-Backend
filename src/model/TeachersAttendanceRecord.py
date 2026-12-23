
from sqlalchemy import (
    Column, Integer, BigInteger, DateTime,
    ForeignKey, func
)
from sqlalchemy.dialects.postgresql import ENUM
from src import db


TeachersAttendanceEventEnum = ENUM(
    "IN", "OUT",
    name="TeachersAttendanceEvent",
    create_type=False,
    inherit_schema=True,
)

class TeachersAttendanceRecord(db.Model):
    __tablename__ = "TeachersAttendanceRecord"
    __table_args__ = (
        {"schema": "public"},
    )

    id = Column(BigInteger, primary_key=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    teacher_id = Column(
        BigInteger,
        ForeignKey("public.TeachersLogin.id", onupdate="CASCADE", ondelete="RESTRICT"),
        nullable=False
    )

    fingerprint_enrollment_id = Column(
        BigInteger,
        ForeignKey(
            "public.FingerprintEnrollments.id",
            onupdate="CASCADE",
            ondelete="RESTRICT"
        ),
        nullable=True
    )

    event_type = Column(TeachersAttendanceEventEnum, nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)

    # Relationships
    teacher = db.relationship(
        "TeachersLogin",
        back_populates="attendance_records"
    )

    fingerprint_enrollment = db.relationship(
        "FingerprintEnrollments",
        back_populates="attendance_records"
    )
