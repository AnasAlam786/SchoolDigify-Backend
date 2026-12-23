
from sqlalchemy import (
    Column, BigInteger, DateTime,
    ForeignKey, func
)
from sqlalchemy.dialects.postgresql import JSONB
from src import db
from src.model.enums import FingerprintEnums


FingerprintDeviceCommandsEnum = FingerprintEnums.FingerprintDeviceCommandsEnum
FingerprintDeviceCommandStatusEnum = FingerprintEnums.FingerprintDeviceCommandStatusEnum

class FingerprintDeviceCommands(db.Model):
    __tablename__ = "FingerprintDeviceCommands"
    __table_args__ = (
        {"schema": "public"},
    )

    id = Column(BigInteger, primary_key=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    device_id = Column(
        BigInteger,
        ForeignKey(
            "public.FingerprintDevices.id",
            onupdate="CASCADE",
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    command_type = Column(
        FingerprintDeviceCommandsEnum,
        nullable=False
    )

    payload = Column(JSONB, nullable=False)

    result = Column(JSONB, nullable=True)

    status = Column(
        FingerprintDeviceCommandStatusEnum,
        nullable=False
    )

    expires_at = Column(DateTime(timezone=True), nullable=True)

    claimed_at = Column(DateTime(timezone=True), nullable=True)

    completed_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    device = db.relationship(
        "FingerprintDevices",
        back_populates="commands"
    )
