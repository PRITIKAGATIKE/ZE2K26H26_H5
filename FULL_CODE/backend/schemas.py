from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    user_id: str = Field(..., min_length=2, max_length=48)
    role: Literal["patient", "asha"]
    passcode: str = Field(..., min_length=4, max_length=64)
    device_id: Optional[str] = None
    platform: str = "android"
    app_version: str = "1.0.0"


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    role: str
    expires_at: datetime
    assigned_asha_id: Optional[str] = None
    assigned_asha_name: Optional[str] = None
    conversation_id: Optional[str] = None


class PatientRegisterRequest(BaseModel):
    patient_id: str = Field(..., min_length=3, max_length=48)
    name: str = Field(..., min_length=1, max_length=120)
    asha_id: Optional[str] = None
    village: str = Field(..., min_length=1, max_length=120)
    preferred_language: str = Field(default="hi-Latn", max_length=48)
    contact_info: Optional[str] = Field(default=None, max_length=120)
    passcode: str = Field(default="1234", min_length=4, max_length=64)
    device_id: Optional[str] = None


class PatientProfileOut(BaseModel):
    patient_id: str
    name: str
    village: str
    preferred_language: str
    contact_info: Optional[str] = None
    assigned_asha_id: str
    assigned_asha_name: str
    conversation_id: str
    priority: str = "normal"
    unread_count: int = 0
    pending_sync_count: int = 0
    last_communication_at: Optional[datetime] = None
    last_sync_at: Optional[datetime] = None


class AttachmentMeta(BaseModel):
    filename: str
    mime_type: str
    size_bytes: int = Field(..., ge=0, le=2 * 1024 * 1024)
    sha256: Optional[str] = None


class SendMessageRequest(BaseModel):
    message_id: str = Field(..., min_length=8, max_length=64)
    conversation_id: Optional[str] = None
    content: str = Field(..., min_length=1, max_length=2000)
    client_timestamp: Optional[datetime] = None
    priority: Literal["normal", "important", "urgent"] = "normal"
    request_ai_response: bool = False
    request_human_asha: bool = True
    attachment: Optional[AttachmentMeta] = None


class MessageOut(BaseModel):
    message_id: str
    conversation_id: str
    sender_id: str
    sender_role: str
    receiver_id: str
    receiver_role: str
    message_type: str
    content: str
    content_hmac: str
    integrity_verified: bool = True
    priority: str
    delivery_status: str
    sync_status: str
    ai_generated: bool
    escalate: bool
    refused: bool
    cited_section_ids: list[str] = Field(default_factory=list)
    requires_human: bool = False
    attachment: Optional[dict] = None
    client_timestamp: datetime
    server_timestamp: datetime


class SendMessageResult(BaseModel):
    deduplicated: bool = False
    message: MessageOut
    ai_reply: Optional[MessageOut] = None
    ai_timings_ms: Optional[dict] = None


class AcknowledgeRequest(BaseModel):
    status: Literal["delivered_to_recipient", "read_by_recipient"] = "read_by_recipient"


class SyncRequest(BaseModel):
    device_id: Optional[str] = None
    last_sync_timestamp: Optional[datetime] = None
    outgoing_messages: list[SendMessageRequest] = Field(default_factory=list)
    acknowledgements: list[dict] = Field(default_factory=list)


class SyncResponse(BaseModel):
    sync_id: str
    synced_at: datetime
    uploaded_results: list[SendMessageResult]
    new_messages: list[MessageOut]
    updated_acknowledgements: list[dict]


class PriorityUpdateRequest(BaseModel):
    priority: Literal["normal", "important", "urgent"]


class InboxConversationOut(BaseModel):
    conversation_id: str
    patient_id: str
    patient_name: str
    village: str
    preferred_language: str
    priority: str
    unread_count: int
    urgent_messages_count: int
    last_message_preview: Optional[str] = None
    last_message_at: Optional[datetime] = None
    last_sync_at: Optional[datetime] = None
    requires_human_attention: bool = False
