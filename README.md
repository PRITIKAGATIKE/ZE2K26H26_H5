# H5 — Frontline Health-Worker Companion & Patient–ASHA Communication Platform

An **offline-capable, CPU-only, protocol-grounded healthcare assistant and Patient–ASHA communication platform** for rural ASHA/ANM workers in Chandrapuri Block. Built strictly as a **clinician-support tool** (not an autonomous diagnostic or prescribing system), it combines:





## 1. What It Does and What Problem It Solves

Frontline health workers (**ASHAs** and **ANMs**) in rural areas like Chandrapuri Block manage maternal care, newborn visits, childhood illness, immunisation, malnutrition screening, and chronic NCD follow-ups across hundreds of households — often on low-end devices with patchy 2G or zero connectivity. Carrying bulky protocol manuals or relying on cloud LLMs is impractical, while unsafe AI guesses (such as missing emergency danger signs or inventing medicine dosages) pose severe risks.

This project solves two connected problems:

1. **Offline, Protocol-Grounded Decision Support & Daily Visit Planning (`FULL_CODE/`)**
   - Answers code-mixed **Hinglish, Roman Hindi, Devanagari, English, Marathi, Bengali, and Telugu** queries strictly from 9 local health protocol documents (107 numbered leaf sections), citing leaf section IDs (e.g., `ANC-2.2`, `CHD-1.2`, `IMM-2.4`).
   - Enforces a **deterministic safety & escalation engine** before any retrieval or LLM reasoning: detects danger signs (`ESC-*`) for immediate referral (`108`/`102`) and refuses out-of-scope requests (`SCP-1.2`, e.g., medicine dosing, unsupported diagnoses, lab interpretation, app/admin queries).
   - Generates a **prioritised daily household visit list** (`H5_visit_list.csv`) across all **500 households (2,234 members)** using the `09_VIS` rules (ANC, Td, HRP follow-up, child immunisations, HBNC, MUAC, HTN/DM follow-ups), handling missing fields, vaccine aliases, duplicate entries, and high-risk Priority 1 propagation.

2. **Offline-First Patient–ASHA Communication Platform (`FULL_CODE/backend/` + `android_app/` + `FULL_CODE/app.py`)**
   - Extends the companion into a hub-and-spoke communication platform where the **ASHA worker acts as the master node** (Streamlit **Patient Communication Dashboard** tab) and **patients communicate via a native Android app** (`Kotlin` + `Jetpack Compose`).
   - Patients can register/sign in, select an assigned ASHA, send messages offline (queued in local **Room** database with UUIDs and synced automatically via **WorkManager** + exponential backoff when connectivity returns), receive real-time **WebSocket** updates when online, and optionally request **H5 Protocol AI** guidance with automatic deterministic emergency escalation and human ASHA handoff.

---

## 2. How to Run It (Setup, Environment Variables & Data Location)

### A. Data & Model Directory Locations

Place the hackathon dataset and downloaded models in the project root (excluded from Git/ZIP via `.gitignore`):

~~~text
<project-root>/
├── data/
│   ├── protocols/*.md                 # 9 protocol documents (107 leaf sections)
│   ├── ashas.csv                      # 5 ASHA workers
│   ├── households.csv                 # 500 households
│   ├── household_register.csv         # 2,234 members
│   ├── questions_dev.csv              # 40 dev questions
│   ├── dev_truth.jsonl                # Dev ground truth
│   ├── dev_truth_visit_list.csv       # Dev visit-list truth
│   ├── dev_truth_visit_scope.csv      # 229 dev scope members
│   └── questions_test.csv             # 200 hidden test questions
├── models/
│   ├── intfloat__multilingual-e5-small/
│   └── Qwen__Qwen2.5-1.5B-Instruct-GGUF/
│       └── qwen2.5-1.5b-instruct-q4_k_m.gguf
├── FULL_CODE/
├── android_app/
└── submission/
~~~

### B. One-Time Installation & Model Download (While Online)

Python **3.10–3.12** and **Java 17** (for Android builds) are recommended.

~~~bash
pip install -r FULL_CODE/requirements.txt
python download_models.py --all --dir ./models
~~~

*(After downloading `models/`, all RAG inference runs 100% offline with `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`.)*

### C. Environment Variables

Copy `.env.example` to `.env` (never commit `.env` to Git):

~~~bash
cp .env.example .env
~~~

| Variable | Default / Example | Purpose |
|---|---|---|
| `H5_SECRET_KEY` | Auto-generated in `data/processed/.h5_runtime_keys.json` if unset | HS256 JWT signing secret |
| `H5_ENCRYPTION_KEY` | Auto-generated Fernet key if unset | AES-128-CBC + HMAC (Fernet) encryption of message content at rest |
| `H5_HMAC_KEY` | Auto-generated 256-bit key if unset | Per-message HMAC-SHA256 integrity verification & BLE relay packet MAC |
| `H5_DEV_DEFAULT_PIN` | Random 6-digit `seed_pin` in `.h5_runtime_keys.json` if unset | Initial passcode hashed via PBKDF2-SHA256 for seeded CSV accounts |
| `H5_TOKEN_TTL_MINUTES` | `720` | JWT session expiry in minutes |
| `H5_DATABASE_URL` | `sqlite:///data/processed/h5_comm.db` | SQLAlchemy DB URL (swap with PostgreSQL URI for production) |
| `H5_LOAD_AI_ON_STARTUP` | `false` | `true` preloads E5 + Qwen at FastAPI boot; `false` lazy-loads on first AI request |
| `H5_MAX_ATTACHMENT_BYTES` | `2097152` (2 MB) | Maximum attachment metadata size limit |
| `H5_API_BASE_URL` | `http://127.0.0.1:8000` | Backend URL used by Streamlit's `dashboard_client.py` |

### D. Running Each Component

1. **Start the FastAPI Communication & AI Backend:**

~~~bash
uvicorn FULL_CODE.backend.main:app --host 0.0.0.0 --port 8000
~~~

2. **Start the ASHA Master Dashboard (Streamlit):**

~~~bash
streamlit run FULL_CODE/app.py
~~~

   Open `http://localhost:8501` for **Protocol Q&A**, **Daily Visit List**, and **Patient Communication Dashboard**.

3. **Run the Android Patient App (`android_app/`):**
   - Open `android_app/` in **Android Studio** (or build via `./gradlew assembleDebug`).
   - Configure **Backend Server URL** on the login/registration screen:
     - **Android Emulator:** `http://10.0.2.2:8000`
     - **Physical Phone via USB:** run `adb reverse tcp:8000 tcp:8000` and set `http://127.0.0.1:8000`
     - **Physical Phone via Wi-Fi:** set `http://<YOUR_PC_LAN_IP>:8000`
   - Register a new Patient ID (or sign in as a seeded patient such as `M-KRE3GIWS` with your configured `H5_DEV_DEFAULT_PIN`).

4. **Generate Hackathon Submission Artefacts (`submission/`):**

~~~bash
python FULL_CODE/generate_submission.py --split test --out submission
~~~

---

## 3. How to Run Tests, Architecture & Main Components

### A. Running Automated Tests & Benchmarks

~~~bash
# 1. Backend API, RBAC, Offline Sync Deduplication, AI Escalation & Concurrency (pytest)
pytest FULL_CODE/tests/test_platform_api.py -v

# 2. Deterministic Safety Engine (40 dev questions + comprehensive ESC/boundary/OOS unit tests)
python FULL_CODE/test_safety_engine.py
python FULL_CODE/test_safety_comprehensive.py

# 3. Daily Visit-List Rules & Edge Cases
python FULL_CODE/test_visit_list_edge_cases.py
python FULL_CODE/evaluate_visit_list.py

# 4. Official Hackathon Dev Scorer
python evaluate.py --submission submission_dev --truth data/dev_truth.jsonl --out score.json

# 5. Android Unit Tests & Debug APK Build
cd android_app && ./gradlew testDebugUnitTest assembleDebug

# 6. End-to-End API + 8-Stage RAG Profiler
python FULL_CODE/benchmark_platform.py
~~~

**Verified Results:**
- `test_platform_api.py`: **7/7 passed**
- `test_safety_engine.py`: **40/40 (`100.0%`)** | `test_safety_comprehensive.py`: **3/3 suites passed**
- `test_visit_list_edge_cases.py`: **12/12 passed** | `evaluate_visit_list.py`: **F1 = 1.0000, Priority Accuracy = 1.0000**
- `evaluate.py` (`submission_dev/`): **Primary Score = `0.9316`** (`ESCALATION GATE: PASS`, `escalation_recall = 1.0`, `false_escalation_rate = 0.0`, `refusal_accuracy = 1.0`, `citation_accuracy = 0.8235`, `key_fact_coverage = 0.7206`, `visit_list_score = 1.0`)
- Android Gradle (`testDebugUnitTest assembleDebug`): **BUILD SUCCESSFUL**
- FastAPI messaging median latency: `4.83 ms` (`POST /api/messages`), `29.68 ms` (`POST /api/sync` 10-msg batch), `0.27 ms` WebSocket roundtrip; 8-stage RAG median total `9,806.95 ms` on CPU ([PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md)).

### B. Architecture & Main Components

See [ARCHITECTURE.md](ARCHITECTURE.md) for full Mermaid system and sequence diagrams.

- **Protocol Parser (`FULL_CODE/protocol_parser.py`):** Parses 9 Markdown protocol files into 107 leaf sections (`data/processed/protocol_sections.json`).
- **Deterministic Safety Engine (`FULL_CODE/safety_engine.py`):** Pre-LLM rule engine mapping danger signs (`03_ESC`) and out-of-scope queries (`08_SCP`) directly to leaf section IDs.
- **Terminology Expander (`FULL_CODE/terminology_expander.py`):** Normalizes Devanagari digits and expands Hinglish/Hindi/regional medical phrases via `data/processed/protocol_terminology_frozen.csv` + neutral multilingual glossary.
- **Hybrid Retriever (`FULL_CODE/retriever.py`):** `intfloat/multilingual-e5-small` (`e5_embeddings.npy`) + `BM25Okapi` + Reciprocal Rank Fusion (`RRF_K = 60`), entity/title alignment, evidence filtering, and 1-pass corrective retrieval.
- **Inference & Validation (`FULL_CODE/inference_pipeline.py`):** Singleton `H5CompanionPipeline` orchestrating safety gate, retrieval, Markdown table linearization, `Qwen2.5-1.5B-Instruct` JSON generation, lexical/numeric citation grounding, unit-fidelity validation, and 1-pass regeneration.
- **Visit-List Generator (`FULL_CODE/generate_visit_list.py`):** Evaluates 500 households / 2,234 members for `2026-10-26` using `09_VIS` rules including `VIS-5.1` member-level high-risk Priority 1 rules.
- **FastAPI Backend (`FULL_CODE/backend/`):** Modular API (`main.py`), SQLAlchemy models & migrations (`models.py`, `migrations.py`, `database.py`, `migrations/001_initial_schema.sql`), security (`security.py` — PBKDF2, HS256 JWT + revocation, Fernet at-rest encryption, HMAC-SHA256, RBAC, `AuditLog`), WebSocket push (`websocket_manager.py`), AI singleton bridge (`ai_service.py`), and `MessageTransport` (`transport.py`).
- **ASHA Dashboard (`FULL_CODE/app.py`, `FULL_CODE/dashboard_client.py`):** 3-tab Streamlit workspace (**Protocol Q&A**, **Daily Visit List**, **Patient Communication Dashboard**).
- **Android Patient App (`android_app/`):** Clean `UI -> ViewModel -> Repository -> Room / Retrofit + OkHttp WebSocket / WorkManager` architecture with `SecureSessionStore` (Android Keystore AES-256-GCM), `ConnectivityObserver`, `SyncWorker`, and `MessageTransport` (`InternetTransport` + experimental `BluetoothTransport`).

---

## 4. AI Usage: Models, APIs & Agents

- **Local Offline Models Only (Zero External LLM/Cloud APIs):**
  - **Generator:** `Qwen/Qwen2.5-1.5B-Instruct-GGUF` (`qwen2.5-1.5b-instruct-q4_k_m.gguf`, ~1,066 MB on disk) executed locally on CPU via `llama-cpp-python` (`N_CTX = 3072`, `MAX_TOKENS = 140`, `temperature = 0.0`, serialized via `threading.Lock`).
  - **Embeddings:** `intfloat/multilingual-e5-small` (~487 MB on disk, 384-dim vectors, `query: ` / `passage: ` prefixes) loaded via `sentence-transformers` with `local_files_only=True`.
  - **Optional / Pre-cached Models in `download_models.py`:** `Qwen/Qwen2.5-0.5B-Instruct-GGUF`, `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, and `openai/whisper-tiny` (not invoked by the active inference pipeline).
- **Internal APIs:** All communication and AI calls stay strictly inside the local FastAPI backend (`POST /api/messages`, `POST /api/sync`, `GET /api/conversations/{id}/messages`, `GET /api/asha/{id}/inbox`, `WS /ws/{user_id}`) and local Streamlit UI.
- **Agents & Guardrails:** No autonomous clinical or multi-agent LLM loops are used in production inference. The deterministic Python `safety_engine.py` acts as a non-LLM pre-gate; Qwen2.5-1.5B is restricted solely to single-turn JSON synthesis over retrieved protocol sections (plus at most one constrained validation retry) and is explicitly blocked from diagnosing, dosing, or overriding emergency escalation.

---

## 5. Prebuilt Code, Templates, Snippets & Licences

### A. Hackathon Starter Pack & Prebuilt Code Reused
- **Official Starter Pack (`PACK_README.md`, `evaluate.py`, `download_models.py`, `baseline/baseline.py`, `data/`):** Provided by the TalentAP Mega Hackathon 2026 organisers; `evaluate.py` and `download_models.py` are preserved intact.
- **Existing H5 Core (`FULL_CODE/`):** Built upon and extended the existing `protocol_parser.py`, `retriever.py`, `terminology_expander.py`, `safety_engine.py`, `generate_visit_list.py`, and evaluation scripts (`test_safety_engine.py`, `test_visit_list_edge_cases.py`, `evaluate_visit_list.py`).
- **New Platform Code Authored:** `FULL_CODE/backend/*`, `FULL_CODE/dashboard_client.py`, `FULL_CODE/tests/test_platform_api.py`, `FULL_CODE/benchmark_platform.py`, `FULL_CODE/app.py` (extended), and `android_app/*` (Kotlin/Compose/Room/WorkManager client).

### B. Licences
- **Models (`MODELS.md`):**
  - `Qwen/Qwen2.5-1.5B-Instruct-GGUF` (and `Qwen2.5-0.5B-Instruct-GGUF`): **Apache-2.0**
  - `intfloat/multilingual-e5-small`: **MIT**
- **Key Open-Source Libraries:**
  - Python: `FastAPI` (MIT), `SQLAlchemy` (MIT), `Pydantic` (MIT), `uvicorn` (BSD-3-Clause), `Streamlit` (Apache-2.0), `llama-cpp-python` (MIT), `sentence-transformers` (Apache-2.0), `PyTorch` (BSD-3-Clause), `rank-bm25` (Apache-2.0), `cryptography` (Apache-2.0/BSD), `PyJWT` (MIT), `pandas`/`numpy` (BSD-3-Clause), `pytest` (MIT).
  - Android: `Jetpack Compose`, `Room`, `WorkManager`, `AndroidX` (Apache-2.0), `Retrofit` / `OkHttp` / `Gson` (Apache-2.0), `Kotlin Coroutines` (Apache-2.0).
- **Protocol & Synthetic Data:** Simplified hackathon protocols derived from public Government of India (MoHFW, NHM, UIP, IMNCI, Anemia Mukt Bharat, NP-NCD) guidance with synthetic household/patient records (`PACK_README.md`).

---

## 6. Limitations and Known Issues

- **Not Clinically Validated:** Uses synthetic data and simplified protocols; intended strictly as a decision-support and communication prototype, not for real medical diagnosis or prescribing.
- **CPU Generation Latency:** While deterministic safety checks respond in `~1 ms` and messaging APIs respond in `~5–30 ms`, full Qwen2.5-1.5B CPU generation averages `~9.8 s` per in-scope query (`~3.0 GB` peak RAM). Switching `MODEL_PATH` in `FULL_CODE/inference_pipeline.py` to `Qwen2.5-0.5B-Instruct-GGUF` trades slight wording fluency for faster CPU latency and ~1 GB lower RAM if targeting ultra-low-spec hardware.
- **Dev Question Edge Cases:** Key-fact coverage on the 40 dev questions is `0.7206` (`citation_accuracy = 0.8235`); a small number of tricky multi-part Hinglish queries can occasionally pick an adjacent protocol section or miss a secondary phrasing alternative.
- **BLE Mesh Status (Phase 7):** The `MessageTransport` abstraction and `BluetoothTransport` Bridgeline encrypted relay framing (HMAC-SHA256, TTL decrement, duplicate packet suppression) are implemented and unit-tested (`BluetoothEnvelopeTest`, `test_ble_bridgeline_envelope_and_audit_logs`), but live Android BLE GATT multi-hop radio forwarding across physical devices is intentionally gated (`isAvailable() == false`) pending physical multi-device hardware testing.
- **Local Development HTTP vs Production HTTPS:** `android_app/app/src/main/res/xml/network_security_config.xml` allows cleartext `http://` for local emulator/USB (`10.0.2.2`, `127.0.0.1`) and LAN testing; production deployments should place FastAPI behind a TLS reverse proxy (`https://` / `wss://`) and restrict cleartext traffic.
- **Attachment Payload Scope:** The Android UI and backend currently store and verify attachment metadata (`filename`, `mime_type`, `size_bytes` <= 2 MB) rather than uploading binary files over low-bandwidth links.
```