import sys
import threading
from pathlib import Path

from .config import CODE_DIR

if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from inference_pipeline import H5CompanionPipeline, MODEL_PATH  # noqa: E402


_pipeline_lock = threading.Lock()
_pipeline_instance: H5CompanionPipeline | None = None


def get_ai_service(load_llm: bool = True) -> H5CompanionPipeline:
    """
    Return the process-wide singleton H5CompanionPipeline.
    Models (multilingual-e5-small and Qwen2.5-1.5B) are loaded once and reused.
    """
    global _pipeline_instance
    if _pipeline_instance is None:
        with _pipeline_lock:
            if _pipeline_instance is None:
                _pipeline_instance = H5CompanionPipeline(
                    model_path=MODEL_PATH,
                    load_llm=load_llm,
                )
    return _pipeline_instance


def run_h5_assistant(question_id: str, question_text: str, pipeline: H5CompanionPipeline | None = None) -> dict:
    """
    Execute the existing H5 safety + hybrid RAG + validation pipeline and wrap
    output with explicit AI provenance and human-handoff metadata.
    """
    pipe = pipeline or get_ai_service(load_llm=True)
    result, details = pipe.answer(
        question_id=question_id,
        question=question_text,
        return_details=True,
    )

    escalate = bool(result["escalate"])
    refused = bool(result["refused"])
    citations = list(result.get("cited_section_ids", []))
    answer_text = result["answer_text"]

    if escalate:
        formatted = (
            f"[AI Safety Alert — Deterministic Protocol Check] {answer_text} "
            f"(Citations: {', '.join(citations) if citations else 'ESC-1.1'}). "
            "Seek immediate medical assistance (call 108/102 or contact your ANM/MO now)."
        )
    elif refused:
        formatted = (
            f"[AI Assistant — Out of Protocol Scope] {answer_text} "
            "Your assigned ASHA worker has been notified for human follow-up."
        )
    else:
        cite_str = ", ".join(citations) if citations else "No citation"
        formatted = (
            f"[AI-Generated Protocol Guidance | {cite_str}] {answer_text} "
            "(Clinician-support only; awaiting ASHA review if needed.)"
        )

    requires_human = escalate or refused or ("does not provide enough information" in answer_text)

    return {
        "answer_text": formatted,
        "raw_answer_text": answer_text,
        "cited_section_ids": citations,
        "escalate": escalate,
        "refused": refused,
        "requires_human": requires_human,
        "latency_ms": result["latency_ms"],
        "timings": details["timings"],
        "retrieval": details.get("retrieval"),
        "regenerated": details.get("regenerated", False),
    }
