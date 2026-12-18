from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from .database import Base


def utcnow():
    return datetime.now(timezone.utc)


class AshaWorker(Base):
    __tablename__ = "asha_workers"

    asha_id = Column(String(32), primary_key=True)
    name = Column(String(120), nullable=False)
    villages_csv = Column(String(256), nullable=False, default="")
    passcode_hash = Column(String(256), nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Patient(Base):
    __tablename__ = "patients"

    patient_id = Column(String(48), primary_key=True)
    name = Column(String(120), nullable=False)
    village = Column(String(120), nullable=False, index=True)
    preferred_language = Column(String(48), nullable=False, default="hi-Latn")
    contact_info = Column(String(120), nullable=True)
    passcode_hash = Column(String(256), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class PatientAshaAssignment(Base):
    __tablename__ = "patient_asha_assignments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    patient_id = Column(String(48), ForeignKey("patients.patient_id", ondelete="CASCADE"), nullable=False, unique=True)
    asha_id = Column(String(32), ForeignKey("asha_workers.asha_id", ondelete="CASCADE"), nullable=False, index=True)
    assigned_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    active = Column(Boolean, nullable=False, default=True)

    patient = relationship("Patient")
    asha = relationship("AshaWorker")


class Conversation(Base):
    __tablename__ = "conversations"

    conversation_id = Column(String(64), primary_key=True)
    patient_id = Column(String(48), ForeignKey("patients.patient_id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    asha_id = Column(String(32), ForeignKey("asha_workers.asha_id", ondelete="CASCADE"), nullable=False, index=True)
    priority = Column(String(16), nullable=False, default="normal", index=True)
    last_message_at = Column(DateTime(timezone=True), nullable=True, index=True)
    last_sync_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Message(Base):
    __tablename__ = "messages"

    message_id = Column(String(64), primary_key=True)
    conversation_id = Column(String(64), ForeignKey("conversations.conversation_id", ondelete="CASCADE"), nullable=False, index=True)
    sender_id = Column(String(48), nullable=False, index=True)
    sender_role = Column(String(16), nullable=False)  # patient | asha | ai | system
    receiver_id = Column(String(48), nullable=False, index=True)
    receiver_role = Column(String(16), nullable=False)
    message_type = Column(String(32), nullable=False)  # patient_message | asha_response | ai_response | system_notification
    content_encrypted = Column(Text, nullable=False)
    content_hmac = Column(String(128), nullable=False)
    attachment_meta_json = Column(Text, nullable=True)
    priority = Column(String(16), nullable=False, default="normal", index=True)
    delivery_status = Column(String(32), nullable=False, default="received_by_server", index=True)
    sync_status = Column(String(32), nullable=False, default="synced")
    ai_generated = Column(Boolean, nullable=False, default=False)
    escalate = Column(Boolean, nullable=False, default=False)
    refused = Column(Boolean, nullable=False, default=False)
    cited_section_ids_json = Column(Text, nullable=False, default="[]")
    requires_human = Column(Boolean, nullable=False, default=False)
    client_timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    server_timestamp = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    __table_args__ = (
        Index("ix_messages_conv_server_ts", "conversation_id", "server_timestamp"),
        Index("ix_messages_receiver_status", "receiver_id", "delivery_status"),
    )


class MessageAcknowledgement(Base):
    __tablename__ = "message_acknowledgements"

    id = Column(Integer, primary_key=True, autoincrement=True)
    message_id = Column(String(64), ForeignKey("messages.message_id", ondelete="CASCADE"), nullable=False, index=True)
    recipient_id = Column(String(48), nullable=False, index=True)
    status = Column(String(32), nullable=False)  # delivered_to_recipient | read_by_recipient
    acknowledged_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    __table_args__ = (
        Index("ix_ack_msg_status", "message_id", "status", unique=True),
    )


class DeviceRegistration(Base):
    __tablename__ = "device_registrations"

    device_id = Column(String(80), primary_key=True)
    user_id = Column(String(48), nullable=False, index=True)
    user_role = Column(String(16), nullable=False)
    platform = Column(String(32), nullable=False, default="android")
    app_version = Column(String(32), nullable=False, default="1.0.0")
    last_seen_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class SyncRecord(Base):
    __tablename__ = "sync_records"

    sync_id = Column(String(64), primary_key=True)
    user_id = Column(String(48), nullable=False, index=True)
    device_id = Column(String(80), nullable=True)
    batch_size = Column(Integer, nullable=False, default=0)
    uploaded_count = Column(Integer, nullable=False, default=0)
    downloaded_count = Column(Integer, nullable=False, default=0)
    synced_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    jti = Column(String(64), primary_key=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    actor_id = Column(String(48), nullable=False, index=True)
    actor_role = Column(String(16), nullable=False)
    action = Column(String(64), nullable=False, index=True)
    target_type = Column(String(32), nullable=False)
    target_id = Column(String(64), nullable=False)
    detail = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
