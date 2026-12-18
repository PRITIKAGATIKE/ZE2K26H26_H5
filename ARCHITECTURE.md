# H5 Platform — System Architecture

## 1. End-to-End Platform Architecture

```mermaid
flowchart TB
    subgraph Android["Patient Android App (Kotlin + Jetpack Compose)"]
        UI["AuthScreen / DashboardScreen"]
        VM["PatientViewModel (StateFlow)"]
        REPO["CommunicationRepository"]
        ROOM["Room DB (Messages, Profiles, PendingAcks)"]
        KEYSTORE["SecureSessionStore (Android Keystore AES-256-GCM)"]
        WM["WorkManager SyncWorker (Exponential Backoff)"]
        CONN["ConnectivityObserver"]
        TR_AND["MessageTransport Interface\n(InternetTransport / BLE Experimental)"]

        UI --> VM --> REPO
        REPO --> ROOM
        REPO --> KEYSTORE
        CONN --> WM --> REPO
        REPO --> TR_AND
    end

    subgraph Backend["FastAPI Communication & AI Backend (Python 3.12)"]
        API["FastAPI REST + WebSocket Server\n(/api/messages, /api/sync, /api/asha/*/inbox, /ws/{user_id})"]
        AUTH["Security Layer\n(PBKDF2 + JWT HS256 + Fernet At-Rest + HMAC + AuditLog)"]
        DB["SQLAlchemy Pool (SQLite WAL / PostgreSQL-ready)"]
        WS["WebSocket ConnectionManager"]
        TR_BE["MessageTransport\n(InternetTransport / BluetoothTransport Bridgeline)"]

        API --> AUTH --> DB
        API --> WS
        API --> TR_BE
    end

    subgraph H5Core["Existing H5 Offline Intelligence Core (Singleton)"]
        SAF["Deterministic Safety Engine\n(03_ESC / 08_SCP pre-LLM gate)"]
        EXP["Multilingual Terminology Expander"]
        RET["Hybrid RAG (E5-small + BM25 + RRF + 1-pass Corrective Retrieval)"]
        QWEN["Qwen2.5-1.5B-Instruct (GGUF CPU + Thread Lock)"]
        VAL["Citation & Unit Validator"]
        VIS["VIS Daily Visit-List Engine (500 HH / 2,234 Members)"]

        SAF --> EXP --> RET --> QWEN --> VAL
    end

    subgraph AshaUI["ASHA Master Node (Streamlit App)"]
        ST_QA["Tab 1: Protocol Q&A"]
        ST_VIS["Tab 2: Daily Visit List"]
        ST_COMM["Tab 3: Patient Communication Dashboard"]
        CLIENT["AshaDashboardClient (HTTP)"]

        ST_COMM --> CLIENT
    end

    TR_AND <-->|"HTTPS / WSS (JSON + JWT)"| API
    CLIENT <-->|"REST + Bearer JWT"| API
    API -->|"In-process singleton"| SAF
    ST_QA -->|"In-process singleton"| SAF
    ST_VIS --> VIS
```

## 2. Offline-First Message & Sync Lifecycle

```mermaid
sequenceDiagram
    participant P as Patient UI
    participant R as Room DB
    participant W as WorkManager (SyncWorker)
    participant B as FastAPI (/api/sync)
    participant A as ASHA Dashboard

    P->>R: Save outgoing message (UUID, status=LOCALLY_SAVED)
    Note over R: Offline: queue as AWAITING_SYNC
    W->>B: Connectivity restored -> Batch upload [UUID]
    B->>B: Deduplicate by message_id + verify HMAC + encrypt at rest
    B->>B: Run deterministic check_safety() -> urgent if ESC match
    B-->>W: Return RECEIVED_BY_SERVER (+ AI reply if requested)
    W->>R: Update status to RECEIVED_BY_SERVER
    A->>B: ASHA opens chat -> POST /api/messages/{id}/acknowledge (READ_BY_RECIPIENT)
    B-->>P: Push ack_update via WebSocket / next /api/sync
    R->>P: Display "Read"
```

## 3. Phase 7 BLE Mesh Extension (Bridgeline Design — Experimental)

The `MessageTransport` interface decouples message persistence from delivery:
- **Active:** `InternetTransport` (REST + WebSockets + WorkManager).
- **Prepared / Experimental (`BluetoothTransport`):** Implements Bridgeline-style encrypted relay packets (`packet_id`, `ttl`, `hop_count`, `sender_hash`, `receiver_hash`, `ciphertext_b64`, `hmac_tag`) so intermediate relay devices cannot read plaintext patient messages, enforce HMAC integrity, decrement TTL, and suppress duplicate packets. Live Android BLE GATT multi-hop radio delivery remains gated (`isAvailable() == false`) until physical multi-device hardware testing is completed.
