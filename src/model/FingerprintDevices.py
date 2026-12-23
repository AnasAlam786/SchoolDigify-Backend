
from sqlalchemy import (
    Column, BigInteger, Text, DateTime, ForeignKey, func
)
from src import db
from src.model.enums import GenericEnums


StatusEnum = GenericEnums.StatusEnum


class FingerprintDevices(db.Model):
    __tablename__ = "FingerprintDevices"
    __table_args__ = (
        {"schema": "public"},
    )

    id = Column(BigInteger, primary_key=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    device_name = Column(Text, nullable=False)
    school_id = Column(
        Text,
        ForeignKey("public.Schools.id", onupdate="CASCADE", ondelete="RESTRICT"),
        nullable=False
    )

    status = Column(StatusEnum, nullable=False)
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    device_code = Column(Text, nullable=False, unique=True)

    # Relationships
    school = db.relationship(
        "Schools",
        back_populates="fingerprint_devices"
    )
    enrollments = db.relationship(
        "FingerprintEnrollments",
        back_populates="device"
    )
    commands = db.relationship(
        "FingerprintDeviceCommands",
        back_populates="device"
    )



