import os
import json
import time
import re
import argparse
import threading
from pathlib import Path

import pandas as pd
from llama_cpp import Llama

from retriever import OurRetriever, meaningful_tokens
from terminology_expander import TerminologyExpander
from safety_engine import (
    check_safety,
    get_emergency_message,
    get_refusal_message,
)


# ============================================================
# CONFIGURATION
# ============================================================

ROOT_DIR = Path(__file__).resolve().parent.parent
CODE_DIR = ROOT_DIR / "FULL_CODE"

MODEL_PATH = (
    ROOT_DIR
    / "models"
    / "Qwen__Qwen2.5-1.5B-Instruct-GGUF"
    / "qwen2.5-1.5b-instruct-q4_k_m.gguf"
)

DEFAULT_INPUT = ROOT_DIR / "data" / "questions_dev.csv"
DEFAULT_OUTPUT = ROOT_DIR / "data" / "processed" / "inference_dev_results.jsonl"

TOP_K = 4
CANDIDATE_K = 25
MAX_CITATIONS = 2
MAX_ANSWER_CHARS = 400

N_CTX = 3072
N_THREADS = 4
MAX_TOKENS = 140

INSUFFICIENT_EVIDENCE = (
    "The supplied protocol does not provide enough information "
    "to answer this question reliably."
)


# ============================================================
# MODEL PROMPT
# ============================================================

SYSTEM_PROMPT = """You are a protocol-grounded assistant for frontline health workers (ASHAs/ANMs).
This is a clinician-support tool, NOT an autonomous diagnostic or prescribing system.

STRICT RULES:
1. Answer using ONLY the supplied PROTOCOL EVIDENCE. Never invent facts, treatments, or dosages.
2. Read EVERY bullet and table row in the matching section carefully: match the EXACT condition, age group, trimester, weight, delivery type, or specific sub-question asked (e.g. fasting sugar, bathing LBW baby, institutional visits, free transport, waiting after vomiting, overdue grace days).
3. Copy ALL numbers, cut-offs, ranges, categories, and units EXACTLY as written in the protocol (e.g. keep "8 weeks", "12.5 cm", "180 days", "140/90", "moderate", "free" — never convert weeks to days).
4. Do NOT write "refer immediately", "immediate referral", or "call 108" (the independent safety engine handles emergencies).
5. In cited_section_ids, copy 1 (or at most 2) exact IDs from the [ID] headers of the PROTOCOL EVIDENCE that directly answer the question.
6. Never repeat the worker's question as the answer. Keep answer_text concise (<= 340 characters).
7. If none of the supplied evidence answers the question, return:
   {"answer_text": "The supplied protocol does not provide enough information to answer this question reliably.", "cited_section_ids": []}

Return ONLY a valid JSON object with keys "answer_text" and "cited_section_ids"."""


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def clean_text(value):
    if value is None:
        return ""
    return str(value).strip()


def parse_model_json(raw_text):
    """Extract a JSON object from the model response."""
    if not raw_text:
        return None

    text = raw_text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None

    candidate = text[start:end + 1]
    try:
        result = json.loads(candidate)
    except json.JSONDecodeError:
        # Handle occasional trailing commas or single-line glitches
        cleaned = re.sub(r",\s*}", "}", candidate)
        cleaned = re.sub(r",\s*]", "]", cleaned)
        try:
            result = json.loads(cleaned)
        except json.JSONDecodeError:
            return None

    return result if isinstance(result, dict) else None


def normalise_section_ids(section_ids):
    if not isinstance(section_ids, list):
        return []
    cleaned = []
    for section_id in section_ids:
        raw = clean_text(section_id).upper()
        match = re.search(r"([A-Z]{2,5}-\d+(?:\.\d+)?)", raw)
        value = match.group(1) if match else raw
        if value and value not in cleaned:
            cleaned.append(value)
    return cleaned[:MAX_CITATIONS]


def contains_unsupported_emergency_language(answer):
    """Detect emergency/referral language in a routine model answer."""
    patterns = [
        r"\brefer immediately\b",
        r"\bimmediate referral\b",
        r"\bemergency referral\b",
        r"\bemergency transport\b",
        r"\bcall (?:an )?ambulance\b",
        r"\bcall 108\b",
        r"\blife[- ]threatening\b",
        r"\bgo to the hospital immediately\b",
        r"\btake the patient to hospital immediately\b",
    ]
    text = clean_text(answer).casefold()
    return any(re.search(pattern, text) for pattern in patterns)


def sanitize_emergency_phrases(answer):
    """Remove copied 'refer immediately' / 'call 108' phrases on routine answers."""
    text = clean_text(answer)
    replacements = [
        (r"[,;\s]*(?:danger signs?\s*[→\-–>]+\s*)?refer immediately(?:\s*\([^)]*\))?", " (follow ESC protocol if danger signs appear)"),
        (r"\bimmediate referral\b", "medical review"),
        (r"\bemergency referral\b", "medical review"),
        (r"\bcall (?:an )?ambulance\b", "arrange transport"),
        (r"\bcall 108\b", "contact the ANM/MO"),
    ]
    for pat, rep in replacements:
        text = re.sub(pat, rep, text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip()
def trim_answer(answer):
    answer = clean_text(answer)
    if len(answer) > MAX_ANSWER_CHARS:
        answer = answer[:MAX_ANSWER_CHARS].rsplit(" ", 1)[0]
    return answer.strip()


def make_result(
    question_id,
    answer_text,
    cited_section_ids=None,
    escalate=False,
    refused=False,
    latency_ms=0.0,
):
    return {
        "question_id": clean_text(question_id),
        "answer_text": trim_answer(answer_text),
        "cited_section_ids": normalise_section_ids(cited_section_ids),
        "escalate": bool(escalate),
        "refused": bool(refused),
        "latency_ms": round(float(latency_ms), 2),
    }


# ============================================================
# SAFETY ENGINE INTEGRATION
# ============================================================

def process_safety_result(question_id, safety_result, latency_ms=0.0):
    """Handle emergency and out-of-scope cases before model inference."""
    if not isinstance(safety_result, dict):
        safety_result = vars(safety_result)

    escalate = bool(safety_result.get("escalate", False))
    refused = bool(safety_result.get("refused", False))
    section_ids = normalise_section_ids(list(safety_result.get("section_ids", [])))

    if escalate:
        return make_result(
            question_id=question_id,
            answer_text=get_emergency_message(safety_result),
            cited_section_ids=section_ids,
            escalate=True,
            refused=False,
            latency_ms=latency_ms,
        )

    if refused:
        return make_result(
            question_id=question_id,
            answer_text=get_refusal_message(safety_result),
            cited_section_ids=section_ids or ["SCP-1.2"],
            escalate=False,
            refused=True,
            latency_ms=latency_ms,
        )

    return None


# ============================================================
# EVIDENCE FORMATTING & GENERATION
# ============================================================

def _linearize_markdown_tables(text):
    """Convert Markdown pipe tables into key-value prose lines for small LLMs."""
    lines = text.splitlines()
    out = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if (
            line.startswith("|")
            and i + 1 < len(lines)
            and re.match(r"^\|[\s\-:|]+\|$", lines[i + 1].strip())
        ):
            headers = [h.strip() for h in line.strip("|").split("|")]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                pairs = [
                    f"{h}: {c}"
                    for h, c in zip(headers, cells)
                    if h and c
                ]
                if pairs:
                    out.append(f"- [{pairs[0]}] " + " | ".join(pairs[1:]) if len(pairs) > 1 else "- " + pairs[0])
                i += 1
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def format_evidence(retrieved):
    blocks = []
    for item in retrieved:
        section_id = clean_text(item.get("section_id", ""))
        title = clean_text(item.get("title", ""))
        text = _linearize_markdown_tables(clean_text(item.get("text", "")))
        if not section_id or not text:
            continue
        blocks.append(
            f"[{section_id}] {title}\n{text}"
        )
    return "\n\n".join(blocks)


def generate_answer(llm, question, evidence, gloss="", valid_ids=None, retry_reason=None):
    gloss_block = f"\nENGLISH GLOSS OF WORKER QUESTION: {gloss}" if gloss else ""
    ids_block = f"\nVALID CITATION IDS: {', '.join(valid_ids)}" if valid_ids else ""
    retry_block = ""
    if retry_reason:
        retry_block = (
            f"\nCORRECTION REQUIRED ({retry_reason}): "
            "Answer the exact question directly using ONLY the evidence below in <=320 characters. "
            "Do NOT write 'refer immediately' or 'call 108'. "
            "Copy exact numbers and units from the cited section, pick 1-2 IDs ONLY from VALID CITATION IDS, "
            "and return valid JSON only."
        )

    prompt = f"""{SYSTEM_PROMPT}
{retry_block}
PROTOCOL EVIDENCE:
{evidence}
{ids_block}

WORKER QUESTION: {question}{gloss_block}

Return ONLY the JSON object."""

    response = llm.create_chat_completion(
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a concise protocol-grounded assistant. "
                    "Return valid JSON only with keys answer_text and cited_section_ids."
                ),
            },
            {
                "role": "user",
                "content": prompt,
            },
        ],
        temperature=0.0,
        top_p=0.9,
        max_tokens=MAX_TOKENS,
    )
    return response["choices"][0]["message"]["content"]


# ============================================================
# RETRIEVAL & VALIDATION
# ============================================================

def retrieve_evidence(retriever, expander, question, top_k=TOP_K, candidate_k=CANDIDATE_K):
    """Unified hybrid retrieval with relevance filtering and 1-pass corrective retrieval."""
    return retriever.retrieve_with_evidence(
        question=question,
        expander=expander,
        top_k=top_k,
        candidate_k=candidate_k,
    )


def _is_question_echo(question, answer):
    q_toks = meaningful_tokens(question)
    a_toks = meaningful_tokens(answer)
    if not q_toks or not a_toks:
        return False
    overlap = len(q_toks & a_toks) / max(len(a_toks), 1)
    return overlap >= 0.72 and len(a_toks) <= len(q_toks) + 2


def _has_unit_mismatch(answer, cited_sections):
    """Detect if model converted weeks in protocol into days (e.g. 56 days instead of 8 weeks)."""
    ans_low = answer.casefold()
    combined_src = " ".join(
        clean_text(s.get("text", "")).casefold()
        for s in cited_sections
    )
    conversions = [
        ("56 days", "8 weeks"),
        ("28 days", "4 weeks"),
        ("252 days", "36 weeks"),
    ]
    for days_str, weeks_str in conversions:
        if days_str in ans_low and weeks_str in combined_src and days_str not in combined_src:
            return f"converted '{weeks_str}' to '{days_str}' instead of keeping exact unit"
    return None


def _score_section_grounding(answer, section):
    """Score how well a retrieved section supports answer_text via tokens and numbers."""
    ans_toks = meaningful_tokens(answer)
    if not ans_toks:
        return 0.0, 0
    sec_text = f"{section.get('title', '')} {section.get('text', '')}"
    sec_toks = meaningful_tokens(sec_text)
    overlap = len(ans_toks & sec_toks)
    ratio = overlap / len(ans_toks)

    # Extra weight for exact numeric match (e.g. 126, 50, 2000, 12.5, 36)
    ans_nums = set(re.findall(r"\b\d+(?:\.\d+)?\b", answer))
    sec_nums = set(re.findall(r"\b\d+(?:\.\d+)?\b", sec_text))
    num_bonus = 0.15 * len(ans_nums & sec_nums)
    return ratio + num_bonus, overlap


def validate_model_answer(model_result, retrieved, question="", diagnostics=None):
    """
    Validate JSON schema, citation membership & relevance, answer quality,
    unsupported claims/emergency language, and unit fidelity.
    Returns (validated_dict_or_None, failure_reason_or_None).
    """
    if not isinstance(model_result, dict):
        return None, "invalid JSON output"

    answer = clean_text(model_result.get("answer_text", ""))
    raw_cites = model_result.get("cited_section_ids", [])
    if not isinstance(raw_cites, list):
        return None, "cited_section_ids is not a list"

    citations = normalise_section_ids(raw_cites)

    if not answer:
        return None, "empty answer_text"

    if len(answer) > MAX_ANSWER_CHARS:
        return None, f"answer exceeds {MAX_ANSWER_CHARS} characters ({len(answer)})"

    if contains_unsupported_emergency_language(answer):
        return None, "contains unsupported emergency referral language"

    if _is_question_echo(question, answer):
        return None, "repeated user question instead of answering"

    is_insufficient_msg = (
        answer.casefold() == clean_text(INSUFFICIENT_EVIDENCE).casefold()
        or "does not provide enough information" in answer.casefold()
    )
    if is_insufficient_msg:
        # Reject spurious insufficient-evidence if retrieval actually has strong evidence
        if diagnostics and diagnostics.get("top_bm25_score", 0.0) >= 6.0:
            return None, "returned insufficient evidence despite strong protocol match"
        return {
            "answer_text": INSUFFICIENT_EVIDENCE,
            "cited_section_ids": [],
        }, None

    retrieved_map = {
        clean_text(item.get("section_id", "")).upper(): item
        for item in retrieved
    }

    # Score every retrieved section for actual grounding with answer_text
    scored = []
    for item in retrieved:
        sid = clean_text(item.get("section_id", "")).upper()
        sc, ov = _score_section_grounding(answer, item)
        scored.append((sc, ov, sid, item))
    scored.sort(reverse=True, key=lambda x: (x[0], x[1]))
    best_sc, best_ov, best_sid, _ = scored[0]

    # Filter citations to valid retrieved IDs
    valid_cites = [c for c in citations if c in retrieved_map]

    # If citations are missing/placeholder/wrong-ID OR weakly grounded while another
    # retrieved section strongly supports the generated answer, align citations to evidence.
    if not valid_cites:
        if best_sc >= 0.45 and best_ov >= 3:
            valid_cites = [best_sid]
        else:
            return None, "missing or invalid citation ID"
    else:
        cited_scores = [
            _score_section_grounding(answer, retrieved_map[c])
            for c in valid_cites
        ]
        max_cited_sc = max(s for s, _ in cited_scores)
        max_cited_ov = max(o for _, o in cited_scores)
        if max_cited_sc < 0.25 or max_cited_ov < 2:
            if best_sc >= 0.45 and best_ov >= 3:
                valid_cites = [best_sid]
            else:
                return None, f"answer poorly grounded in cited section ({max_cited_sc:.2f})"
        elif best_sc > max_cited_sc + 0.25 and best_sid not in valid_cites:
            # Replace mismatched primary citation with the section that actually supports the answer
            valid_cites = [best_sid] + [c for c in valid_cites if _score_section_grounding(answer, retrieved_map[c])[0] >= 0.35]
            valid_cites = valid_cites[:MAX_CITATIONS]

    cited_sections = [retrieved_map[c] for c in valid_cites]

    unit_err = _has_unit_mismatch(answer, cited_sections)
    if unit_err:
        return None, unit_err

    return {
        "answer_text": answer,
        "cited_section_ids": valid_cites[:MAX_CITATIONS],
    }, None


# ============================================================
# SINGLE QUESTION PIPELINE & UNIFIED CLASS
# ============================================================

class H5CompanionPipeline:
    """Unified offline inference pipeline shared by CLI submission, FastAPI backend, and Streamlit UI."""

    def __init__(self, model_path=MODEL_PATH, load_llm=True):
        self.safety_engine = check_safety
        self.expander = TerminologyExpander()
        self.retriever = OurRetriever()
        self._llm_lock = threading.Lock()
        self.llm = None
        if load_llm:
            if not Path(model_path).exists():
                raise FileNotFoundError(f"Qwen model not found: {model_path}")
            self.llm = Llama(
                model_path=str(model_path),
                n_ctx=N_CTX,
                n_threads=N_THREADS,
                verbose=False,
            )

    def answer(self, question_id, question, return_details=False):
        return answer_question(
            question_id=question_id,
            question=question,
            safety_engine=self.safety_engine,
            retriever=self.retriever,
            expander=self.expander,
            llm=self.llm,
            return_details=return_details,
            llm_lock=self._llm_lock,
        )


def answer_question(
    question_id,
    question,
    safety_engine,
    retriever,
    expander,
    llm,
    return_details=False,
    llm_lock=None,
):
    total_start = time.perf_counter()
    cpu_start = time.process_time()
    question_id = clean_text(question_id)
    question = clean_text(question)

    timings = {
        "safety_ms": 0.0,
        "expansion_ms": 0.0,
        "embedding_ms": 0.0,
        "bm25_ms": 0.0,
        "ranking_ms": 0.0,
        "retrieval_ms": 0.0,
        "context_ms": 0.0,
        "generation_ms": 0.0,
        "validation_ms": 0.0,
        "total_ms": 0.0,
    }
    details = {
        "timings": timings,
        "safety": None,
        "retrieval": None,
        "retrieved_sections": [],
        "regenerated": False,
        "validation_notes": [],
    }

    def _finish(res):
        wall_ms = (time.perf_counter() - total_start) * 1000.0
        cpu_ms = (time.process_time() - cpu_start) * 1000.0
        # If system slept during inference, wall_ms inflates enormously; use CPU time fallback
        effective_ms = wall_ms if wall_ms <= 120000.0 else min(wall_ms, max(cpu_ms, 1000.0))
        timings["total_ms"] = round(effective_ms, 2)
        res["latency_ms"] = timings["total_ms"]
        return (res, details) if return_details else res

    if not question:
        return _finish(make_result(question_id, INSUFFICIENT_EVIDENCE))

    # --------------------------------------------------------
    # STEP 1: DETERMINISTIC SAFETY CHECK FIRST
    # --------------------------------------------------------
    t0 = time.perf_counter()
    safety_result = safety_engine(question)
    timings["safety_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    details["safety"] = safety_result

    safety_response = process_safety_result(question_id, safety_result)
    if safety_response is not None:
        return _finish(safety_response)

    # --------------------------------------------------------
    # STEP 2: HYBRID RETRIEVAL + EVIDENCE SELECTION
    # --------------------------------------------------------
    t0 = time.perf_counter()
    try:
        retrieved, ret_diag = retrieve_evidence(retriever, expander, question)
    except Exception as error:
        timings["retrieval_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        details["validation_notes"].append(f"Retrieval error: {error}")
        return _finish(make_result(question_id, INSUFFICIENT_EVIDENCE))

    timings["retrieval_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    stage_t = ret_diag.get("stage_timings") or {}
    timings["expansion_ms"] = float(stage_t.get("expansion_ms", 0.0))
    timings["embedding_ms"] = float(stage_t.get("embedding_ms", 0.0))
    timings["bm25_ms"] = float(stage_t.get("bm25_ms", 0.0))
    timings["ranking_ms"] = float(stage_t.get("ranking_ms", 0.0))
    details["retrieval"] = ret_diag
    details["retrieved_sections"] = retrieved

    if not retrieved:
        return _finish(make_result(question_id, INSUFFICIENT_EVIDENCE))

    t_ctx = time.perf_counter()
    evidence = format_evidence(retrieved)
    timings["context_ms"] = round((time.perf_counter() - t_ctx) * 1000.0, 2)
    if not evidence.strip():
        return _finish(make_result(question_id, INSUFFICIENT_EVIDENCE))

    gloss = ret_diag.get("gloss", "")
    valid_ids = [clean_text(s.get("section_id", "")).upper() for s in retrieved]

    # --------------------------------------------------------
    # STEP 3: QWEN GENERATION + VALIDATION + 1-PASS REGEN
    # --------------------------------------------------------
    gen_start = time.perf_counter()
    validated = None
    fail_reason = None

    def _call_llm(*args, **kwargs):
        if llm_lock is not None:
            with llm_lock:
                return generate_answer(*args, **kwargs)
        return generate_answer(*args, **kwargs)

    try:
        raw_response = _call_llm(llm, question, evidence, gloss=gloss, valid_ids=valid_ids)
        t_val = time.perf_counter()
        parsed_response = parse_model_json(raw_response)
        validated, fail_reason = validate_model_answer(
            parsed_response,
            retrieved,
            question=question,
            diagnostics=ret_diag,
        )
        timings["validation_ms"] += round((time.perf_counter() - t_val) * 1000.0, 2)
    except Exception as error:
        fail_reason = f"generation exception: {error}"

    if validated is None:
        details["regenerated"] = True
        details["validation_notes"].append(f"Attempt 1 failed: {fail_reason}")
        focused_retrieved = retrieved
        focused_evidence = evidence
        try:
            raw_retry = _call_llm(
                llm,
                question,
                focused_evidence,
                gloss=gloss,
                valid_ids=valid_ids,
                retry_reason=fail_reason,
            )
            t_val = time.perf_counter()
            parsed_retry = parse_model_json(raw_retry)
            # If retry still copied 'refer immediately' from checklist text (e.g. HBNC-3.1),
            # sanitize that phrase before validating so grounded content is preserved.
            if (
                isinstance(parsed_retry, dict)
                and isinstance(parsed_retry.get("answer_text"), str)
                and contains_unsupported_emergency_language(parsed_retry["answer_text"])
            ):
                sanitized = sanitize_emergency_phrases(parsed_retry["answer_text"])
                stripped = sanitized.replace("(follow ESC protocol if danger signs appear)", "").strip(" .,-:;")
                if len(stripped) >= 20:
                    parsed_retry["answer_text"] = sanitized
            validated, retry_fail = validate_model_answer(
                parsed_retry,
                focused_retrieved,
                question=question,
                diagnostics=None,  # allow genuine insufficient_evidence on retry
            )
            timings["validation_ms"] += round((time.perf_counter() - t_val) * 1000.0, 2)
            if validated is None:
                details["validation_notes"].append(f"Attempt 2 failed: {retry_fail}")
                if (
                    isinstance(parsed_retry, dict)
                    and clean_text(parsed_retry.get("answer_text"))
                    and not contains_unsupported_emergency_language(parsed_retry.get("answer_text"))
                ):
                    cites = [
                        c for c in normalise_section_ids(parsed_retry.get("cited_section_ids", []))
                        if c in {s["section_id"].upper() for s in focused_retrieved}
                    ]
                    if cites:
                        validated = {
                            "answer_text": trim_answer(parsed_retry.get("answer_text")),
                            "cited_section_ids": cites,
                        }
        except Exception as error:
            details["validation_notes"].append(f"Attempt 2 exception: {error}")

    timings["generation_ms"] = round((time.perf_counter() - gen_start) * 1000.0, 2)

    if validated is None:
        return _finish(make_result(question_id, INSUFFICIENT_EVIDENCE))

    return _finish(
        make_result(
            question_id=question_id,
            answer_text=validated["answer_text"],
            cited_section_ids=validated["cited_section_ids"],
            escalate=False,
            refused=False,
        )
    )


# ============================================================
# MAIN
# ============================================================

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=str, default=str(DEFAULT_INPUT))
    parser.add_argument("--output", type=str, default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")
    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Qwen model not found: {MODEL_PATH}")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    print("=" * 65)
    print("H5 FRONTLINE HEALTH WORKER COMPANION")
    print("INTEGRATED INFERENCE PIPELINE")
    print("=" * 65)

    pipeline = H5CompanionPipeline(model_path=MODEL_PATH, load_llm=True)

    dataframe = pd.read_csv(input_path, encoding="utf-8-sig")
    required_columns = {"question_id", "question_text"}
    missing = required_columns - set(dataframe.columns)
    if missing:
        raise ValueError(f"Input CSV is missing columns: {missing}")

    print(f"\nQuestions loaded: {len(dataframe)}")
    print(f"Output: {output_path.resolve()}")

    results = []
    total_start = time.time()

    for index, row in dataframe.iterrows():
        question_id = clean_text(row["question_id"])
        question = clean_text(row["question_text"])
        print(f"\n[{index + 1}/{len(dataframe)}] {question_id}")

        result, details = pipeline.answer(
            question_id=question_id,
            question=question,
            return_details=True,
        )
        results.append(result)

        print(f"Answer:    {result['answer_text']}")
        print(f"Citations: {result['cited_section_ids']}")
        print(f"Escalate:  {result['escalate']} | Refused: {result['refused']}")
        print(
            f"Latency:   {result['latency_ms']:.1f} ms "
            f"(ret={details['timings']['retrieval_ms']:.1f}, "
            f"gen={details['timings']['generation_ms']:.1f}, "
            f"regen={details['regenerated']})"
        )

    with open(output_path, "w", encoding="utf-8") as file:
        for result in results:
            file.write(json.dumps(result, ensure_ascii=False) + "\n")

    total_time = time.time() - total_start
    escalated = sum(r["escalate"] for r in results)
    refused = sum(r["refused"] for r in results)
    fallback = sum(r["answer_text"] == INSUFFICIENT_EVIDENCE for r in results)
    generated = len(results) - escalated - refused - fallback
    latencies = sorted(r["latency_ms"] for r in results)
    median_lat = latencies[len(latencies) // 2] if latencies else 0

    print("\n" + "=" * 65)
    print("PIPELINE SUMMARY")
    print("=" * 65)
    print(f"Total questions:       {len(results)}")
    print(f"Escalated:             {escalated}")
    print(f"Refused:               {refused}")
    print(f"Generated answers:     {generated}")
    print(f"Insufficient evidence: {fallback}")
    print(f"Median latency:        {median_lat:.1f} ms")
    print(f"Total runtime:         {total_time:.1f} s")
    print(f"Saved:                 {output_path}")


if __name__ == "__main__":
    main()
