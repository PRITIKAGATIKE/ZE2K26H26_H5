# H5 Platform — Performance Benchmark Report

Measured locally on Windows CPU (12 logical cores, `Qwen2.5-1.5B-Instruct q4_k_m` + `intfloat/multilingual-e5-small` + FastAPI SQLite WAL).

## 1. Messaging & Synchronisation Latency

| Metric | Median (ms) | P95 (ms) | Notes |
|---|---:|---:|---|
| `GET /api/health` | 1.98 | 4.81 | Connection-pooled SQLite WAL |
| `POST /api/messages` (direct) | 4.83 | 7.84 | Fernet encryption + HMAC + audit log |
| `POST /api/sync` (10-msg batch) | 29.68 | 39.63 | Deduplicated batch upload + delta pull |
| Concurrent `POST /api/messages` (10 workers) | 37.76 | 50.95 | 20 messages across 10 threads |
| WebSocket `/ws/{user_id}` roundtrip | 0.27 | 0.4 | Live push channel |

## 2. Granular RAG Stage Latency (In-Scope Protocol Queries)

- **Singleton cold model load (`E5 + Qwen2.5-1.5B` loaded once):** `5146.91 ms`
- **All-query median / P95 (incl. deterministic safety fast-path):** `9587.83 ms` / `16202.76 ms`
- **Peak RAM (loaded models + FastAPI/TestClient):** `3033.12 MB`

| Pipeline Stage | Median (ms) | P95 (ms) | Optimisation Applied |
|---|---:|---:|---|
| Safety engine (`safety_ms`) | 0.97 | 1.93 | Pre-LLM deterministic regex fast-path (~0.5 ms exit for ESC/OOS) |
| Terminology expansion (`expansion_ms`) | 15.58 | 21.6 | In-memory frozen CSV + multilingual map |
| Embedding generation (`embedding_ms`) | 29.3 | 125.81 | Precomputed `e5_embeddings.npy` passage cache |
| BM25 retrieval (`bm25_ms`) | 1.2 | 2.41 | Pre-tokenized in-memory `BM25Okapi` index |
| Hybrid RRF ranking (`ranking_ms`) | 0.36 | 0.49 | Controlled `candidate_k=25`, `top_k=4` |
| Context construction (`context_ms`) | 0.12 | 0.23 | Pre-parsed `protocol_sections.json` + table linearization |
| Qwen2.5-1.5B inference (`generation_ms`) | 9762.26 | 16722.21 | Singleton Llama context + `threading.Lock` + `MAX_TOKENS=140` |
| Output validation (`validation_ms`) | 0.67 | 1.06 | Lexical + numeric citation grounding |
| **Total RAG Response (`total_ms`)** | **9806.95** | **16867.95** | **Offline CPU execution** |

## 3. Optimisation Summary (Before vs After)

- **Before (`inference_pipeline.py` baseline):** `N_CTX=4096`, `MAX_TOKENS=220`, `TOP_K=5`, `median_latency_ms_reported=12084.0 ms` (`score.json` baseline), no stage-level lock, and non-pooled raw table prompts causing frequent retries.
- **After:** `N_CTX=3072`, `MAX_TOKENS=140`, `TOP_K=4`, linearized tables, singleton model sharing + `_llm_lock`, SQLite WAL + connection pooling + indexed queries, achieving `0.9316` dev score (up from `0.7728`), sub-10 ms messaging API median latency, and single-load offline RAM reuse.
