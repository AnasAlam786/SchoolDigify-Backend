from sqlalchemy import (
    Column, Integer, BigInteger, Text, DateTime,
    ForeignKey, func, Index, text
)
from sqlalchemy.dialects.postgresql import ENUM
from src import db
from src.model.enums import GenericEnums


StatusEnum = GenericEnums.StatusEnum

class FingerprintEnrollments(db.Model):
    __tablename__ = "FingerprintEnrollments"
    __table_args__ = (
        Index(
            "uq_active_device_sensor_finger",
            "device_id",
            "sensor_finger_id",
            unique=True,
            postgresql_where=text("status = 'active'")
        ),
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

    device_id = Column(
        BigInteger,
        ForeignKey("public.FingerprintDevices.id", onupdate="CASCADE", ondelete="RESTRICT"),
        nullable=False
    )

    finger_name = Column(Text, nullable=True)
    status = Column(StatusEnum, nullable=False)
    sensor_finger_id = Column(BigInteger, nullable=False)
    enrolled_at = Column(DateTime(timezone=True), nullable=False)

    # Relationships
    teacher = db.relationship(
        "TeachersLogin",
        back_populates="fingerprint_enrollments"
    )
    device = db.relationship(
        "FingerprintDevices",
        back_populates="enrollments"
    )

    attendance_records = db.relationship(
        "TeachersAttendanceRecord",
        back_populates="fingerprint_enrollment"
    )

