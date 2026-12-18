import json
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import desc
from sqlalchemy.orm import Session

from .ai_service import get_ai_service, run_h5_assistant
from .config import CODE_DIR, settings
from .database import SessionLocal, engine, get_db
from .migrations import run_migrations, seed_reference_data
from .models import (
    AshaWorker,
    AuditLog,
    Conversation,
    DeviceRegistration,
    Message,
    MessageAcknowledgement,
    Patient,
    PatientAshaAssignment,
    RevokedToken,
    SyncRecord,
)
from .schemas import (
    AcknowledgeRequest,
    AuthTokenResponse,
    InboxConversationOut,
    LoginRequest,
    MessageOut,
    PatientProfileOut,
    PatientRegisterRequest,
    PriorityUpdateRequest,
    SendMessageRequest,
    SendMessageResult,
    SyncRequest,
    SyncResponse,
)
from .security import (
    compute_hmac,
    create_access_token,
    decode_access_token,
    decrypt_content,
    encrypt_content,
    get_current_user,
    hash_secret,
    log_audit,
    verify_hmac,
    verify_secret,
)
from .transport import BluetoothTransport, InternetTransport
from .websocket_manager import ws_manager

if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from safety_engine import check_safety  # noqa: E402


# Lightweight in-memory metadata cache (patient_id -> (patient_name, village, asha_id, conversation_id))
_assignment_cache: dict[str, dict] = {}
_internet_transport = InternetTransport()
_ble_transport = BluetoothTransport(relay_key=settings.hmac_key.encode("utf-8"))


def _invalidate_patient_cache(patient_id: str | None = None) -> None:
    if patient_id is None:
        _assignment_cache.clear()
    else:
        _assignment_cache.pop(patient_id, None)


def _get_patient_assignment_cached(db: Session, patient_id: str) -> dict | None:
    if patient_id in _assignment_cache:
        return _assignment_cache[patient_id]
    patient = db.get(Patient, patient_id)
    if not patient:
        return None
    assignment = db.query(PatientAshaAssignment).filter_by(patient_id=patient_id, active=True).first()
    if not assignment:
        return None
    conv = db.query(Conversation).filter_by(patient_id=patient_id).first()
    asha = db.get(AshaWorker, assignment.asha_id)
    entry = {
        "patient_id": patient.patient_id,
        "patient_name": patient.name,
        "village": patient.village,
        "preferred_language": patient.preferred_language,
        "contact_info": patient.contact_info,
        "asha_id": assignment.asha_id,
        "asha_name": asha.name if asha else assignment.asha_id,
        "conversation_id": conv.conversation_id if conv else f"CONV-{patient.patient_id}-{assignment.asha_id}",
    }
    _assignment_cache[patient_id] = entry
    return entry


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _message_to_out(msg: Message) -> MessageOut:
    plaintext = decrypt_content(msg.content_encrypted)
    client_ts = _ensure_utc(msg.client_timestamp)
    server_ts = _ensure_utc(msg.server_timestamp)
    verified = verify_hmac(msg.message_id, msg.sender_id, plaintext, client_ts.isoformat(), msg.content_hmac)
    try:
        cited = json.loads(msg.cited_section_ids_json or "[]")
    except Exception:
        cited = []
    try:
        attach = json.loads(msg.attachment_meta_json) if msg.attachment_meta_json else None
    except Exception:
        attach = None

    return MessageOut(
        message_id=msg.message_id,
        conversation_id=msg.conversation_id,
        sender_id=msg.sender_id,
        sender_role=msg.sender_role,
        receiver_id=msg.receiver_id,
        receiver_role=msg.receiver_role,
        message_type=msg.message_type,
        content=plaintext,
        content_hmac=msg.content_hmac,
        integrity_verified=verified,
        priority=msg.priority,
        delivery_status=msg.delivery_status,
        sync_status=msg.sync_status,
        ai_generated=bool(msg.ai_generated),
        escalate=bool(msg.escalate),
        refused=bool(msg.refused),
        cited_section_ids=cited,
        requires_human=bool(msg.requires_human),
        attachment=attach,
        client_timestamp=client_ts,
        server_timestamp=server_ts,
    )


def _resolve_asha_for_village(db: Session, village: str) -> AshaWorker | None:
    target = village.strip().casefold()
    for asha in db.query(AshaWorker).filter_by(active=True).all():
        villages = [v.strip().casefold() for v in asha.villages_csv.split(";") if v.strip()]
        if target in villages:
            return asha
    return db.query(AshaWorker).filter_by(active=True).first()


def _authorize_conversation(user: dict, conv: Conversation) -> None:
    uid = user["sub"]
    role = user["role"]
    if role == "patient" and conv.patient_id != uid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this conversation")
    if role == "asha" and conv.asha_id != uid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Patient is not assigned to this ASHA")


def _upsert_device(db: Session, device_id: str | None, user_id: str, role: str, platform: str = "android", app_version: str = "1.0.0") -> None:
    if not device_id:
        return
    dev = db.get(DeviceRegistration, device_id)
    now = datetime.now(timezone.utc)
    if dev is None:
        db.add(
            DeviceRegistration(
                device_id=device_id,
                user_id=user_id,
                user_role=role,
                platform=platform,
                app_version=app_version,
                last_seen_at=now,
            )
        )
    else:
        dev.user_id = user_id
        dev.user_role = role
        dev.last_seen_at = now
    db.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    run_migrations(engine)
    with SessionLocal() as db:
        seed_reference_data(db)
    if settings.load_ai_on_startup:
        get_ai_service(load_llm=True)
    yield


app = FastAPI(
    title="H5 Patient-ASHA Communication API",
    version="1.0.0",
    description="Offline-first Patient-ASHA messaging, sync, and protocol-grounded H5 AI assistant API.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check(db: Session = Depends(get_db)):
    asha_count = db.query(AshaWorker).count()
    patient_count = db.query(Patient).count()
    msg_count = db.query(Message).count()
    return {
        "status": "ok",
        "ashas": asha_count,
        "patients": patient_count,
        "messages": msg_count,
        "websocket_connections": ws_manager.active_count(),
        "transports": [
            _internet_transport.capabilities(),
            _ble_transport.capabilities(),
        ],
    }


@app.get("/api/ashas")
def list_ashas(db: Session = Depends(get_db)):
    ashas = db.query(AshaWorker).filter_by(active=True).order_by(AshaWorker.asha_id).all()
    return [
        {
            "asha_id": a.asha_id,
            "name": a.name,
            "villages": [v.strip() for v in a.villages_csv.split(";") if v.strip()],
        }
        for a in ashas
    ]


@app.post("/api/auth/login", response_model=AuthTokenResponse)
def login(req: LoginRequest, db: Session = Depends(get_db)):
    if req.role == "asha":
        asha = db.get(AshaWorker, req.user_id)
        if not asha or not verify_secret(req.passcode, asha.passcode_hash):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid ASHA credentials")
        token, _jti, exp = create_access_token(asha.asha_id, "asha")
        _upsert_device(db, req.device_id, asha.asha_id, "asha", req.platform, req.app_version)
        log_audit(db, asha.asha_id, "asha", "login", "asha_worker", asha.asha_id)
        return AuthTokenResponse(
            access_token=token,
            user_id=asha.asha_id,
            role="asha",
            expires_at=exp,
        )

    patient = db.get(Patient, req.user_id)
    if not patient or not verify_secret(req.passcode, patient.passcode_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid patient credentials")
    info = _get_patient_assignment_cached(db, patient.patient_id)
    token, _jti, exp = create_access_token(patient.patient_id, "patient")
    _upsert_device(db, req.device_id, patient.patient_id, "patient", req.platform, req.app_version)
    log_audit(db, patient.patient_id, "patient", "login", "patient", patient.patient_id)
    return AuthTokenResponse(
        access_token=token,
        user_id=patient.patient_id,
        role="patient",
        expires_at=exp,
        assigned_asha_id=info["asha_id"] if info else None,
        assigned_asha_name=info["asha_name"] if info else None,
        conversation_id=info["conversation_id"] if info else None,
    )


@app.post("/api/auth/logout")
def logout(user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    jti = user.get("jti")
    exp_ts = user.get("exp")
    if jti:
        exp_dt = datetime.fromtimestamp(exp_ts, tz=timezone.utc) if exp_ts else datetime.now(timezone.utc)
        if db.get(RevokedToken, jti) is None:
            db.add(RevokedToken(jti=jti, expires_at=exp_dt))
            db.commit()
    log_audit(db, user["sub"], user["role"], "logout", user["role"], user["sub"])
    return {"status": "logged_out"}


@app.post("/api/patients/register", response_model=AuthTokenResponse)
def register_patient(req: PatientRegisterRequest, db: Session = Depends(get_db)):
    existing = db.get(Patient, req.patient_id)
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Patient ID already registered")

    if req.asha_id:
        asha = db.get(AshaWorker, req.asha_id)
        if not asha:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"ASHA {req.asha_id} not found")
    else:
        asha = _resolve_asha_for_village(db, req.village)
        if not asha:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No active ASHA worker available")

    patient = Patient(
        patient_id=req.patient_id.strip(),
        name=req.name.strip(),
        village=req.village.strip(),
        preferred_language=req.preferred_language.strip(),
        contact_info=req.contact_info.strip() if req.contact_info else None,
        passcode_hash=hash_secret(req.passcode),
    )
    db.add(patient)
    db.flush()

    db.add(
        PatientAshaAssignment(
            patient_id=patient.patient_id,
            asha_id=asha.asha_id,
            active=True,
        )
    )
    conv_id = f"CONV-{patient.patient_id}-{asha.asha_id}"
    db.add(
        Conversation(
            conversation_id=conv_id,
            patient_id=patient.patient_id,
            asha_id=asha.asha_id,
            priority="normal",
        )
    )
    db.commit()

    _invalidate_patient_cache(patient.patient_id)
    _upsert_device(db, req.device_id, patient.patient_id, "patient")
    log_audit(
        db,
        patient.patient_id,
        "patient",
        "register_patient",
        "patient",
        patient.patient_id,
        detail=f"assigned_asha={asha.asha_id}, village={patient.village}",
    )

    token, _jti, exp = create_access_token(patient.patient_id, "patient")
    return AuthTokenResponse(
        access_token=token,
        user_id=patient.patient_id,
        role="patient",
        expires_at=exp,
        assigned_asha_id=asha.asha_id,
        assigned_asha_name=asha.name,
        conversation_id=conv_id,
    )


@app.get("/api/patients/{patient_id}", response_model=PatientProfileOut)
def get_patient(patient_id: str, user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    info = _get_patient_assignment_cached(db, patient_id)
    if not info:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

    if user["role"] == "patient" and user["sub"] != patient_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot view another patient's profile")
    if user["role"] == "asha" and info["asha_id"] != user["sub"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Patient is not assigned to this ASHA")

    conv = db.get(Conversation, info["conversation_id"])
    unread_count = (
        db.query(Message)
        .filter(
            Message.conversation_id == info["conversation_id"],
            Message.receiver_id == user["sub"],
            Message.delivery_status != "read_by_recipient",
        )
        .count()
    )
    log_audit(db, user["sub"], user["role"], "view_patient_profile", "patient", patient_id)
    return PatientProfileOut(
        patient_id=info["patient_id"],
        name=info["patient_name"],
        village=info["village"],
        preferred_language=info["preferred_language"],
        contact_info=info["contact_info"],
        assigned_asha_id=info["asha_id"],
        assigned_asha_name=info["asha_name"],
        conversation_id=info["conversation_id"],
        priority=conv.priority if conv else "normal",
        unread_count=unread_count,
        last_communication_at=_ensure_utc(conv.last_message_at) if conv and conv.last_message_at else None,
        last_sync_at=_ensure_utc(conv.last_sync_at) if conv and conv.last_sync_at else None,
    )


@app.get("/api/asha/{asha_id}/patients", response_model=list[PatientProfileOut])
def get_asha_patients(
    asha_id: str,
    village: Optional[str] = None,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user["role"] != "asha" or user["sub"] != asha_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot view another ASHA's patients")

    convs = db.query(Conversation).filter(Conversation.asha_id == asha_id).all()
    out: list[PatientProfileOut] = []
    for conv in convs:
        info = _get_patient_assignment_cached(db, conv.patient_id)
        if not info:
            continue
        if village and info["village"].casefold() != village.strip().casefold():
            continue
        unread_count = (
            db.query(Message)
            .filter(
                Message.conversation_id == conv.conversation_id,
                Message.receiver_id == asha_id,
                Message.delivery_status != "read_by_recipient",
            )
            .count()
        )
        out.append(
            PatientProfileOut(
                patient_id=info["patient_id"],
                name=info["patient_name"],
                village=info["village"],
                preferred_language=info["preferred_language"],
                contact_info=info["contact_info"],
                assigned_asha_id=info["asha_id"],
                assigned_asha_name=info["asha_name"],
                conversation_id=conv.conversation_id,
                priority=conv.priority,
                unread_count=unread_count,
                last_communication_at=_ensure_utc(conv.last_message_at) if conv.last_message_at else None,
                last_sync_at=_ensure_utc(conv.last_sync_at) if conv.last_sync_at else None,
            )
        )
    out.sort(key=lambda x: ({"urgent": 0, "important": 1, "normal": 2}.get(x.priority, 2), x.name))
    return out


async def _process_outgoing_message(
    req: SendMessageRequest,
    user: dict,
    db: Session,
) -> SendMessageResult:
    # 1. Idempotency check via UUID message_id
    existing = db.get(Message, req.message_id)
    if existing is not None:
        conv = db.get(Conversation, existing.conversation_id)
        if conv:
            _authorize_conversation(user, conv)
        return SendMessageResult(
            deduplicated=True,
            message=_message_to_out(existing),
            ai_reply=None,
        )

    uid = user["sub"]
    role = user["role"]

    if role == "patient":
        info = _get_patient_assignment_cached(db, uid)
        if not info:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient assignment not found")
        conv = db.get(Conversation, info["conversation_id"])
        if req.conversation_id and req.conversation_id != conv.conversation_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot post to another conversation")
        sender_id, sender_role = uid, "patient"
        receiver_id, receiver_role = info["asha_id"], "asha"
        msg_type = "patient_message"
    else:
        if not req.conversation_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="ASHA messages require conversation_id")
        conv = db.get(Conversation, req.conversation_id)
        if not conv:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
        _authorize_conversation(user, conv)
        sender_id, sender_role = uid, "asha"
        receiver_id, receiver_role = conv.patient_id, "patient"
        msg_type = "asha_response"

    client_ts = _ensure_utc(req.client_timestamp)
    server_ts = datetime.now(timezone.utc)

    # Deterministic safety check ALWAYS executes on patient messages before any AI/chat handling
    safety_result = check_safety(req.content) if role == "patient" else {"escalate": False, "refused": False, "section_ids": []}
    is_emergency = bool(safety_result.get("escalate", False))

    effective_priority = "urgent" if is_emergency else req.priority
    requires_human = (role == "patient") and (req.request_human_asha or is_emergency)

    attach_json = json.dumps(req.attachment.model_dump()) if req.attachment else None
    msg_hmac = compute_hmac(req.message_id, sender_id, req.content, client_ts.isoformat())

    msg = Message(
        message_id=req.message_id,
        conversation_id=conv.conversation_id,
        sender_id=sender_id,
        sender_role=sender_role,
        receiver_id=receiver_id,
        receiver_role=receiver_role,
        message_type=msg_type,
        content_encrypted=encrypt_content(req.content),
        content_hmac=msg_hmac,
        attachment_meta_json=attach_json,
        priority=effective_priority,
        delivery_status="received_by_server",
        sync_status="synced",
        ai_generated=False,
        escalate=is_emergency,
        refused=bool(safety_result.get("refused", False)) if role == "patient" else False,
        cited_section_ids_json=json.dumps(list(safety_result.get("section_ids", []))),
        requires_human=requires_human,
        client_timestamp=client_ts,
        server_timestamp=server_ts,
    )
    db.add(msg)

    conv.last_message_at = server_ts
    conv.last_sync_at = server_ts
    if effective_priority == "urgent" or (effective_priority == "important" and conv.priority == "normal"):
        conv.priority = effective_priority
    db.commit()
    db.refresh(msg)

    msg_out = _message_to_out(msg)
    _internet_transport.send_envelope({"message_id": msg.message_id})
    log_audit(db, uid, role, "send_message", "message", msg.message_id, detail=f"conv={conv.conversation_id}, pri={effective_priority}")

    # Push live notification to recipient via WebSocket
    await ws_manager.send_to_user(receiver_id, {"event": "new_message", "message": msg_out.model_dump(mode="json")})

    ai_reply_out = None
    ai_timings = None

    # Trigger deterministic safety alert immediately on emergency OR full H5 RAG when requested
    if role == "patient" and (is_emergency or req.request_ai_response):
        if is_emergency:
            from safety_engine import get_emergency_message  # noqa: E402

            cites = list(safety_result.get("section_ids", []))
            alert_text = (
                f"[AI Safety Alert — Deterministic Protocol Check | {', '.join(cites) or 'ESC-1.1'}] "
                f"{get_emergency_message(safety_result)} "
                "Do not wait for a routine reply — seek immediate medical care (call 108/102) and contact your ANM/ASHA now."
            )
            ai_data = {
                "answer_text": alert_text,
                "cited_section_ids": cites,
                "escalate": True,
                "refused": False,
                "requires_human": True,
                "timings": {"safety_ms": 0.5, "total_ms": 0.5},
            }
        else:
            ai_data = await run_in_threadpool(run_h5_assistant, msg.message_id, req.content)

        ai_msg_id = str(uuid.uuid4())
        ai_ts = datetime.now(timezone.utc)
        ai_content = ai_data["answer_text"]
        ai_hmac = compute_hmac(ai_msg_id, "H5-AI-ASSISTANT", ai_content, ai_ts.isoformat())
        ai_msg = Message(
            message_id=ai_msg_id,
            conversation_id=conv.conversation_id,
            sender_id="H5-AI-ASSISTANT",
            sender_role="ai",
            receiver_id=sender_id,
            receiver_role="patient",
            message_type="system_notification" if ai_data["escalate"] else "ai_response",
            content_encrypted=encrypt_content(ai_content),
            content_hmac=ai_hmac,
            priority="urgent" if ai_data["escalate"] else "normal",
            delivery_status="received_by_server",
            sync_status="synced",
            ai_generated=True,
            escalate=bool(ai_data["escalate"]),
            refused=bool(ai_data["refused"]),
            cited_section_ids_json=json.dumps(ai_data["cited_section_ids"]),
            requires_human=bool(ai_data["requires_human"] or req.request_human_asha),
            client_timestamp=ai_ts,
            server_timestamp=ai_ts,
        )
        db.add(ai_msg)
        if ai_data["requires_human"] and not msg.requires_human:
            msg.requires_human = True
        conv.last_message_at = ai_ts
        db.commit()
        db.refresh(ai_msg)

        ai_reply_out = _message_to_out(ai_msg)
        ai_timings = ai_data.get("timings")
        log_audit(
            db,
            "H5-AI-ASSISTANT",
            "ai",
            "ai_reply",
            "message",
            ai_msg.message_id,
            detail=f"for={msg.message_id}, esc={ai_data['escalate']}, cites={ai_data['cited_section_ids']}",
        )
        await ws_manager.send_to_user(sender_id, {"event": "new_message", "message": ai_reply_out.model_dump(mode="json")})
        await ws_manager.send_to_user(receiver_id, {"event": "new_message", "message": ai_reply_out.model_dump(mode="json")})

    return SendMessageResult(
        deduplicated=False,
        message=msg_out,
        ai_reply=ai_reply_out,
        ai_timings_ms=ai_timings,
    )


@app.post("/api/messages", response_model=SendMessageResult)
async def send_message(
    req: SendMessageRequest,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return await _process_outgoing_message(req, user, db)


@app.get("/api/conversations/{conversation_id}/messages", response_model=list[MessageOut])
def get_conversation_messages(
    conversation_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    since: Optional[datetime] = None,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conv = db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    _authorize_conversation(user, conv)

    q = db.query(Message).filter(Message.conversation_id == conversation_id)
    if since is not None:
        q = q.filter(Message.server_timestamp > _ensure_utc(since))
    rows = q.order_by(Message.client_timestamp.asc(), Message.server_timestamp.asc()).offset(offset).limit(limit).all()
    log_audit(db, user["sub"], user["role"], "read_conversation", "conversation", conversation_id, detail=f"count={len(rows)}")
    return [_message_to_out(m) for m in rows]


@app.get("/api/asha/{asha_id}/inbox", response_model=list[InboxConversationOut])
def get_asha_inbox(
    asha_id: str,
    village: Optional[str] = None,
    priority: Optional[str] = None,
    unread_only: bool = False,
    search: Optional[str] = None,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user["role"] != "asha" or user["sub"] != asha_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot access another ASHA's inbox")

    convs = db.query(Conversation).filter(Conversation.asha_id == asha_id).all()
    inbox: list[InboxConversationOut] = []
    search_low = search.strip().casefold() if search else None

    for conv in convs:
        info = _get_patient_assignment_cached(db, conv.patient_id)
        if not info:
            continue
        if village and info["village"].casefold() != village.strip().casefold():
            continue
        if priority and conv.priority != priority:
            continue
        if search_low and (search_low not in info["patient_id"].casefold() and search_low not in info["patient_name"].casefold()):
            continue

        unread_msgs = (
            db.query(Message)
            .filter(
                Message.conversation_id == conv.conversation_id,
                Message.receiver_id == asha_id,
                Message.delivery_status != "read_by_recipient",
            )
            .all()
        )
        unread_count = len(unread_msgs)
        if unread_only and unread_count == 0:
            continue

        urgent_count = (
            db.query(Message)
            .filter(
                Message.conversation_id == conv.conversation_id,
                Message.priority == "urgent",
                Message.delivery_status != "read_by_recipient",
            )
            .count()
        )
        last_msg = (
            db.query(Message)
            .filter(Message.conversation_id == conv.conversation_id)
            .order_by(desc(Message.server_timestamp))
            .first()
        )
        preview = decrypt_content(last_msg.content_encrypted)[:120] if last_msg else None
        needs_human = any(m.requires_human for m in unread_msgs)

        inbox.append(
            InboxConversationOut(
                conversation_id=conv.conversation_id,
                patient_id=info["patient_id"],
                patient_name=info["patient_name"],
                village=info["village"],
                preferred_language=info["preferred_language"],
                priority=conv.priority,
                unread_count=unread_count,
                urgent_messages_count=urgent_count,
                last_message_preview=preview,
                last_message_at=_ensure_utc(conv.last_message_at) if conv.last_message_at else None,
                last_sync_at=_ensure_utc(conv.last_sync_at) if conv.last_sync_at else None,
                requires_human_attention=needs_human,
            )
        )

    pri_order = {"urgent": 0, "important": 1, "normal": 2}
    inbox.sort(
        key=lambda x: (
            pri_order.get(x.priority, 2),
            -(x.last_message_at.timestamp() if x.last_message_at else 0.0),
        )
    )
    return inbox


def _apply_ack(db: Session, message_id: str, user: dict, ack_status: str) -> dict:
    msg = db.get(Message, message_id)
    if not msg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")
    conv = db.get(Conversation, msg.conversation_id)
    if conv:
        _authorize_conversation(user, conv)

    uid = user["sub"]
    # Only the intended recipient (not the sender!) can mark delivered/read
    if msg.receiver_id != uid and not (msg.sender_role == "ai" and conv and conv.patient_id == uid):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the recipient can acknowledge delivery/read")

    now = datetime.now(timezone.utc)
    existing_ack = (
        db.query(MessageAcknowledgement)
        .filter_by(message_id=message_id, status=ack_status)
        .first()
    )
    if existing_ack is None:
        db.add(
            MessageAcknowledgement(
                message_id=message_id,
                recipient_id=uid,
                status=ack_status,
                acknowledged_at=now,
            )
        )

    # Status progression: received_by_server -> delivered_to_recipient -> read_by_recipient
    rank = {"received_by_server": 1, "delivered_to_recipient": 2, "read_by_recipient": 3}
    if rank.get(ack_status, 0) > rank.get(msg.delivery_status, 0):
        msg.delivery_status = ack_status

    db.commit()
    return {
        "message_id": message_id,
        "delivery_status": msg.delivery_status,
        "acknowledged_by": uid,
        "acknowledged_at": now.isoformat(),
    }


@app.post("/api/messages/{message_id}/acknowledge")
async def acknowledge_message(
    message_id: str,
    req: AcknowledgeRequest,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ack = _apply_ack(db, message_id, user, req.status)
    msg = db.get(Message, message_id)
    log_audit(db, user["sub"], user["role"], "acknowledge_message", "message", message_id, detail=req.status)
    if msg:
        await ws_manager.send_to_user(msg.sender_id, {"event": "ack_update", "ack": ack})
    return ack


@app.post("/api/conversations/{conversation_id}/priority")
async def update_conversation_priority(
    conversation_id: str,
    req: PriorityUpdateRequest,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user["role"] != "asha":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only ASHA workers can update conversation priority")
    conv = db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    _authorize_conversation(user, conv)

    conv.priority = req.priority
    db.commit()
    log_audit(db, user["sub"], "asha", "update_priority", "conversation", conversation_id, detail=req.priority)
    await ws_manager.send_to_user(
        conv.patient_id,
        {"event": "priority_update", "conversation_id": conversation_id, "priority": req.priority},
    )
    return {"conversation_id": conversation_id, "priority": conv.priority}


@app.post("/api/sync", response_model=SyncResponse)
async def batch_sync(
    req: SyncRequest,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    uid = user["sub"]
    role = user["role"]
    _upsert_device(db, req.device_id, uid, role)

    uploaded_results: list[SendMessageResult] = []
    for outgoing in req.outgoing_messages:
        res = await _process_outgoing_message(outgoing, user, db)
        uploaded_results.append(res)

    updated_acks: list[dict] = []
    for ack_item in req.acknowledgements:
        mid = ack_item.get("message_id")
        st = ack_item.get("status", "delivered_to_recipient")
        if mid and st in {"delivered_to_recipient", "read_by_recipient"}:
            try:
                updated_acks.append(_apply_ack(db, mid, user, st))
            except HTTPException:
                pass

    # Delta download: only messages newer than last_sync_timestamp in authorized conversations
    if role == "patient":
        convs = db.query(Conversation).filter(Conversation.patient_id == uid).all()
    else:
        convs = db.query(Conversation).filter(Conversation.asha_id == uid).all()
    conv_ids = [c.conversation_id for c in convs]

    new_msgs_out: list[MessageOut] = []
    if conv_ids:
        q = db.query(Message).filter(Message.conversation_id.in_(conv_ids))
        if req.last_sync_timestamp is not None:
            q = q.filter(Message.server_timestamp > _ensure_utc(req.last_sync_timestamp))
        rows = q.order_by(Message.client_timestamp.asc(), Message.server_timestamp.asc()).limit(500).all()
        new_msgs_out = [_message_to_out(m) for m in rows]

        # Also return latest delivery status on messages sent by this user
        sent_rows = (
            db.query(Message)
            .filter(Message.conversation_id.in_(conv_ids), Message.sender_id == uid)
            .order_by(desc(Message.server_timestamp))
            .limit(200)
            .all()
        )
        for sm in sent_rows:
            updated_acks.append({"message_id": sm.message_id, "delivery_status": sm.delivery_status})

    now = datetime.now(timezone.utc)
    for c in convs:
        c.last_sync_at = now

    sync_id = str(uuid.uuid4())
    db.add(
        SyncRecord(
            sync_id=sync_id,
            user_id=uid,
            device_id=req.device_id,
            batch_size=len(req.outgoing_messages),
            uploaded_count=sum(1 for r in uploaded_results if not r.deduplicated),
            downloaded_count=len(new_msgs_out),
            synced_at=now,
        )
    )
    db.commit()

    return SyncResponse(
        sync_id=sync_id,
        synced_at=now,
        uploaded_results=uploaded_results,
        new_messages=new_msgs_out,
        updated_acknowledgements=updated_acks,
    )


@app.get("/api/audit-logs")
def get_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user["role"] != "asha":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only ASHA workers can inspect audit logs")
    logs = db.query(AuditLog).order_by(desc(AuditLog.created_at)).limit(limit).all()
    return [
        {
            "id": l.id,
            "actor_id": l.actor_id,
            "actor_role": l.actor_role,
            "action": l.action,
            "target_type": l.target_type,
            "target_id": l.target_id,
            "detail": l.detail,
            "created_at": _ensure_utc(l.created_at).isoformat(),
        }
        for l in logs
    ]


@app.post("/api/transport/ble-envelope/test")
def test_ble_relay_envelope(
    payload: dict,
    user: dict = Depends(get_current_user),
):
    """
    Phase 7 Bridgeline envelope verification helper.
    Demonstrates encrypted relay packet creation, HMAC check, TTL decrement,
    and duplicate suppression without exposing plaintext to relay nodes.
    """
    packet_id = payload.get("packet_id") or str(uuid.uuid4())
    receiver_id = payload.get("receiver_id", "ASHA-096P")
    plaintext = payload.get("plaintext", "test")
    ciphertext_b64 = encrypt_content(plaintext)
    env = _ble_transport.build_encrypted_envelope(
        packet_id=packet_id,
        sender_id=user["sub"],
        receiver_id=receiver_id,
        encrypted_payload_b64=ciphertext_b64,
        ttl=int(payload.get("ttl", 4)),
    )
    ok, status_msg, forwarded = _ble_transport.accept_relay_packet(env)
    dup_ok, dup_msg, _ = _ble_transport.accept_relay_packet(env)
    return {
        "transport": _ble_transport.capabilities(),
        "envelope": env,
        "first_relay_hop": {"accepted": ok, "reason": status_msg, "forwarded_ttl": forwarded["ttl"] if forwarded else None},
        "duplicate_relay_check": {"accepted": dup_ok, "reason": dup_msg},
    }


@app.websocket("/ws/{user_id}")
async def websocket_endpoint(
    websocket: WebSocket,
    user_id: str,
    token: Optional[str] = Query(default=None),
):
    if not token:
        auth_header = websocket.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header.split(" ", 1)[1].strip()
    if not token:
        await websocket.close(code=4401)
        return

    with SessionLocal() as db:
        try:
            payload = decode_access_token(token, db)
        except HTTPException:
            await websocket.close(code=4401)
            return

    if payload["sub"] != user_id:
        await websocket.close(code=4403)
        return

    await ws_manager.connect(user_id, websocket)
    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        await ws_manager.disconnect(user_id, websocket)
