import os
import sys
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
CODE_DIR = ROOT_DIR / "FULL_CODE"
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

# Use an isolated temporary SQLite database for tests so production/dev DB is untouched
_TEST_DB = Path(tempfile.gettempdir()) / f"h5_test_{uuid.uuid4().hex[:8]}.db"
os.environ["H5_DATABASE_URL"] = f"sqlite:///{_TEST_DB.as_posix()}"
os.environ["H5_LOAD_AI_ON_STARTUP"] = "false"

from FULL_CODE.backend.main import app  # noqa: E402
from FULL_CODE.backend.database import SessionLocal, engine  # noqa: E402
from FULL_CODE.backend.migrations import run_migrations, seed_reference_data  # noqa: E402
from FULL_CODE.backend import ai_service  # noqa: E402


@pytest.fixture(scope="module")
def client():
    run_migrations(engine)
    with SessionLocal() as db:
        seed_reference_data(db, max_demo_patients_per_asha=2)
    with TestClient(app) as tc:
        yield tc
    engine.dispose()
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(_TEST_DB) + suffix)
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass


def _auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _register_patient(client: TestClient, patient_id: str, village: str = "Amrapur", asha_id: str = "ASHA-096P") -> dict:
    resp = client.post(
        "/api/patients/register",
        json={
            "patient_id": patient_id,
            "name": f"Test {patient_id}",
            "asha_id": asha_id,
            "village": village,
            "preferred_language": "hi-Latn",
            "passcode": "1234",
            "device_id": f"dev-{patient_id}",
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _login_asha(client: TestClient, asha_id: str) -> dict:
    resp = client.post(
        "/api/auth/login",
        json={"user_id": asha_id, "role": "asha", "passcode": "1234"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_health_and_asha_directory(client: TestClient):
    h = client.get("/api/health")
    assert h.status_code == 200
    data = h.json()
    assert data["status"] == "ok"
    assert data["ashas"] >= 5

    ashas = client.get("/api/ashas")
    assert ashas.status_code == 200
    ids = {a["asha_id"] for a in ashas.json()}
    assert {"ASHA-096P", "ASHA-RRR5", "ASHA-YFK5"}.issubset(ids)


def test_patient_asha_messaging_and_acknowledgements(client: TestClient):
    p_auth = _register_patient(client, "P-MSG-01", village="Amrapur", asha_id="ASHA-096P")
    a_auth = _login_asha(client, "ASHA-096P")
    conv_id = p_auth["conversation_id"]

    # 1. Patient sends message
    mid = str(uuid.uuid4())
    send_resp = client.post(
        "/api/messages",
        headers=_auth_headers(p_auth["access_token"]),
        json={
            "message_id": mid,
            "conversation_id": conv_id,
            "content": "Didi kal ANC checkup kab hai?",
            "priority": "important",
            "request_ai_response": False,
            "request_human_asha": True,
        },
    )
    assert send_resp.status_code == 200
    res = send_resp.json()
    assert res["deduplicated"] is False
    assert res["message"]["delivery_status"] == "received_by_server"
    assert res["message"]["integrity_verified"] is True

    # 2. ASHA sees message in inbox
    inbox = client.get("/api/asha/ASHA-096P/inbox", headers=_auth_headers(a_auth["access_token"]))
    assert inbox.status_code == 200
    conv_entry = next(c for c in inbox.json() if c["conversation_id"] == conv_id)
    assert conv_entry["unread_count"] >= 1
    assert conv_entry["priority"] == "important"

    # 3. ASHA acknowledges delivery and read
    ack = client.post(
        f"/api/messages/{mid}/acknowledge",
        headers=_auth_headers(a_auth["access_token"]),
        json={"status": "read_by_recipient"},
    )
    assert ack.status_code == 200
    assert ack.json()["delivery_status"] == "read_by_recipient"

    # 4. ASHA replies
    reply_mid = str(uuid.uuid4())
    rep = client.post(
        "/api/messages",
        headers=_auth_headers(a_auth["access_token"]),
        json={
            "message_id": reply_mid,
            "conversation_id": conv_id,
            "content": "Kal subah 10 baje sub-centre par aa jana.",
            "priority": "normal",
        },
    )
    assert rep.status_code == 200

    # 5. Patient receives reply in conversation history
    msgs = client.get(f"/api/conversations/{conv_id}/messages", headers=_auth_headers(p_auth["access_token"]))
    assert msgs.status_code == 200
    ids = [m["message_id"] for m in msgs.json()]
    assert mid in ids and reply_mid in ids


def test_offline_batch_sync_deduplication_and_ordering(client: TestClient):
    p_auth = _register_patient(client, "P-SYNC-01", village="Kesarganj", asha_id="ASHA-YFK5")
    conv_id = p_auth["conversation_id"]

    m1 = str(uuid.uuid4())
    m2 = str(uuid.uuid4())
    t1 = "2026-12-18T09:00:00+00:00"
    t2 = "2026-12-18T09:05:00+00:00"

    batch = {
        "device_id": "dev-offline-1",
        "outgoing_messages": [
            {
                "message_id": m1,
                "conversation_id": conv_id,
                "content": "Pehla offline message",
                "client_timestamp": t1,
                "priority": "normal",
                "request_ai_response": False,
                "request_human_asha": True,
            },
            {
                "message_id": m2,
                "conversation_id": conv_id,
                "content": "Doosra offline message",
                "client_timestamp": t2,
                "priority": "normal",
                "request_ai_response": False,
                "request_human_asha": True,
            },
        ],
        "acknowledgements": [],
    }

    sync1 = client.post("/api/sync", headers=_auth_headers(p_auth["access_token"]), json=batch)
    assert sync1.status_code == 200
    assert len(sync1.json()["uploaded_results"]) == 2
    assert all(not r["deduplicated"] for r in sync1.json()["uploaded_results"])

    # Re-sending identical batch must deduplicate without creating duplicates
    sync2 = client.post("/api/sync", headers=_auth_headers(p_auth["access_token"]), json=batch)
    assert sync2.status_code == 200
    assert all(r["deduplicated"] for r in sync2.json()["uploaded_results"])

    msgs = client.get(f"/api/conversations/{conv_id}/messages", headers=_auth_headers(p_auth["access_token"])).json()
    m_ids = [m["message_id"] for m in msgs]
    assert m_ids.count(m1) == 1
    assert m_ids.count(m2) == 1
    assert m_ids.index(m1) < m_ids.index(m2)


def test_rbac_access_control_and_logout_revocation(client: TestClient):
    p1 = _register_patient(client, "P-RBAC-1", village="Amrapur", asha_id="ASHA-096P")
    p2 = _register_patient(client, "P-RBAC-2", village="Dhanpura", asha_id="ASHA-L9R8")
    asha_amrapur = _login_asha(client, "ASHA-096P")

    # Unauthenticated blocked
    assert client.get(f"/api/patients/{p1['user_id']}").status_code == 401
    assert client.get("/api/asha/ASHA-096P/inbox").status_code == 401

    # Patient 1 cannot read Patient 2's profile or conversation
    assert client.get(f"/api/patients/{p2['user_id']}", headers=_auth_headers(p1["access_token"])).status_code == 403
    assert client.get(f"/api/conversations/{p2['conversation_id']}/messages", headers=_auth_headers(p1["access_token"])).status_code == 403

    # ASHA-096P cannot access ASHA-L9R8's inbox or Patient 2 (assigned to ASHA-L9R8)
    assert client.get("/api/asha/ASHA-L9R8/inbox", headers=_auth_headers(asha_amrapur["access_token"])).status_code == 403
    assert client.get(f"/api/conversations/{p2['conversation_id']}/messages", headers=_auth_headers(asha_amrapur["access_token"])).status_code == 403

    # Logout revokes JWT
    out = client.post("/api/auth/logout", headers=_auth_headers(p1["access_token"]))
    assert out.status_code == 200
    assert client.get(f"/api/patients/{p1['user_id']}", headers=_auth_headers(p1["access_token"])).status_code == 401


def test_ai_safety_escalation_and_rag_integration(client: TestClient, monkeypatch):
    p_auth = _register_patient(client, "P-AI-01", village="Amrapur", asha_id="ASHA-096P")
    conv_id = p_auth["conversation_id"]

    # 1. Deterministic emergency escalation triggers immediately even without requesting AI
    esc_resp = client.post(
        "/api/messages",
        headers=_auth_headers(p_auth["access_token"]),
        json={
            "message_id": str(uuid.uuid4()),
            "conversation_id": conv_id,
            "content": "7 mahine pregnant hai, pair aur chehra suja hai, sir dard bhi hai",
            "priority": "normal",
            "request_ai_response": False,
            "request_human_asha": True,
        },
    )
    assert esc_resp.status_code == 200
    esc_data = esc_resp.json()
    assert esc_data["message"]["escalate"] is True
    assert esc_data["message"]["priority"] == "urgent"
    assert esc_data["ai_reply"] is not None
    assert esc_data["ai_reply"]["escalate"] is True
    assert "ESC-2.3" in esc_data["ai_reply"]["cited_section_ids"]

    # 2. Non-emergency AI-assisted query preserves AI label, citations, and human handoff flag
    def fake_rag(question_id: str, question_text: str):
        return {
            "answer_text": "[AI-Generated Protocol Guidance | ANC-2.2] Take one Red IFA tablet daily for 180 days after delivery. (Clinician-support only; awaiting ASHA review if needed.)",
            "raw_answer_text": "Take one Red IFA tablet daily for 180 days after delivery.",
            "cited_section_ids": ["ANC-2.2"],
            "escalate": False,
            "refused": False,
            "requires_human": False,
            "latency_ms": 12.0,
            "timings": {"safety_ms": 0.4, "retrieval_ms": 4.0, "generation_ms": 7.6, "total_ms": 12.0},
        }

    monkeypatch.setattr("FULL_CODE.backend.main.run_h5_assistant", fake_rag)

    ai_resp = client.post(
        "/api/messages",
        headers=_auth_headers(p_auth["access_token"]),
        json={
            "message_id": str(uuid.uuid4()),
            "conversation_id": conv_id,
            "content": "Delivery ke baad IFA goli kitne din leni hai?",
            "priority": "normal",
            "request_ai_response": True,
            "request_human_asha": True,
        },
    )
    assert ai_resp.status_code == 200
    ai_reply = ai_resp.json()["ai_reply"]
    assert ai_reply["ai_generated"] is True
    assert "AI-Generated" in ai_reply["content"]
    assert ai_reply["cited_section_ids"] == ["ANC-2.2"]
    assert ai_reply["requires_human"] is True


def test_ble_bridgeline_envelope_and_audit_logs(client: TestClient):
    p_auth = _register_patient(client, "P-BLE-01", village="Amrapur", asha_id="ASHA-096P")
    a_auth = _login_asha(client, "ASHA-096P")

    ble = client.post(
        "/api/transport/ble-envelope/test",
        headers=_auth_headers(p_auth["access_token"]),
        json={"receiver_id": "ASHA-096P", "plaintext": "Sensitive patient check", "ttl": 4},
    )
    assert ble.status_code == 200
    body = ble.json()
    assert body["transport"]["multi_hop_verified"] is False
    assert "Sensitive patient check" not in body["envelope"]["ciphertext_b64"]
    assert body["first_relay_hop"]["accepted"] is True
    assert body["first_relay_hop"]["forwarded_ttl"] == 3
    assert body["duplicate_relay_check"]["accepted"] is False

    logs = client.get("/api/audit-logs", headers=_auth_headers(a_auth["access_token"]))
    assert logs.status_code == 200
    assert len(logs.json()) >= 1


def test_concurrent_conversations_messaging(client: TestClient):
    patients = [_register_patient(client, f"P-CONC-{i}", village="Amrapur", asha_id="ASHA-096P") for i in range(5)]

    def send_one(p_info):
        r = client.post(
            "/api/messages",
            headers=_auth_headers(p_info["access_token"]),
            json={
                "message_id": str(uuid.uuid4()),
                "conversation_id": p_info["conversation_id"],
                "content": f"Concurrent check from {p_info['user_id']}",
                "priority": "normal",
                "request_ai_response": False,
                "request_human_asha": True,
            },
        )
        return r.status_code

    with ThreadPoolExecutor(max_workers=5) as ex:
        statuses = list(ex.map(send_one, patients))
    assert all(s == 200 for s in statuses)
