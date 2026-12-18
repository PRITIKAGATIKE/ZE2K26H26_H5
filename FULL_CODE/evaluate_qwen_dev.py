
from pathlib import Path
import json
import re
import time

import pandas as pd
from llama_cpp import Llama
from retriever import OurRetriever


# --------------------------------------------------
# PATHS AND SETTINGS
# --------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent

MODEL_PATH = (
    ROOT / "models" /
    "Qwen__Qwen2.5-1.5B-Instruct-GGUF" /
    "qwen2.5-1.5b-instruct-q4_k_m.gguf"
)

QUESTIONS_PATH = ROOT / "data" / "questions_dev.csv"

OUTPUT_PATH = (
    ROOT / "data" / "processed" /
    "qwen_dev_generation.jsonl"
)

TOP_K = 5
MAX_CITATIONS = 2


# --------------------------------------------------
# LOAD MODEL
# --------------------------------------------------

if not MODEL_PATH.exists():
    raise FileNotFoundError(f"Model not found: {MODEL_PATH}")

print("=" * 60)
print("QWEN2.5 DEVELOPMENT EVALUATION")
print("=" * 60)

print("\nLoading Qwen2.5 1.5B...")

llm = Llama(
    model_path=str(MODEL_PATH),
    n_ctx=4096,
    n_threads=4,
    verbose=False
)

print("Qwen loaded successfully.")


# --------------------------------------------------
# LOAD RETRIEVER AND QUESTIONS
# --------------------------------------------------

print("\nLoading OurRetriever...")
retriever = OurRetriever()

questions = pd.read_csv(
    QUESTIONS_PATH,
    encoding="utf-8-sig"
)

print(f"Loaded {len(questions)} development questions.")


# --------------------------------------------------
# HELPER: PARSE MODEL JSON
# --------------------------------------------------

def parse_model_json(raw):
    raw = raw.strip()

    # Handle accidental Markdown code fences.
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Attempt to extract the first JSON object.
        match = re.search(r"\{.*\}", raw, re.DOTALL)

        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass

    return None


# --------------------------------------------------
# GENERATE ANSWER
# --------------------------------------------------

def generate_answer(question, evidence):
    prompt = f"""
You are an assistant for frontline health workers.

Answer the worker's question using ONLY the protocol
evidence supplied below.

Rules:
1. Never invent medical facts, treatments or dosages.
2. Do not use outside medical knowledge.
3. Preserve important numbers, ages, timings and conditions.
4. If the evidence does not answer the question, clearly
   explain that the supplied protocol does not provide
   enough information.
5. Cite only section IDs that directly support your answer.
6. Use no more than {MAX_CITATIONS} section IDs.
7. Keep the answer concise and below 400 characters.
8. Do not decide whether an emergency escalation is required.
   That decision will be handled separately by Python.

Return ONLY valid JSON in this format:

{{
  "answer": "Your answer here",
  "section_ids": ["SECTION-ID"],
  "insufficient_evidence": false
}}

If no supplied section supports the answer, return:

{{
  "answer": "The supplied protocol does not provide enough information.",
  "section_ids": [],
  "insufficient_evidence": true
}}

PROTOCOL EVIDENCE:
{evidence}

WORKER QUESTION:
{question}
"""

    response = llm.create_chat_completion(
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a protocol-grounded assistant. "
                    "Follow the JSON format exactly. "
                    "Never invent information."
                )
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        temperature=0.1,
        max_tokens=300
    )

    return response["choices"][0]["message"]["content"]


# --------------------------------------------------
# RUN EVALUATION
# --------------------------------------------------

OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

results = []
valid_json_count = 0
valid_citation_count = 0
invalid_json_ids = []

start_all = time.time()

with OUTPUT_PATH.open("w", encoding="utf-8") as output_file:

    for index, row in questions.iterrows():

        qid = str(row["question_id"])
        question = str(row["question_text"])

        print(f"\n[{index + 1}/{len(questions)}] {qid}")
        print("Question:", question)

        # Retrieve relevant protocol sections.
        retrieved = retriever.retrieve(
            question,
            top_k=TOP_K,
            candidate_k=15
        )

        evidence_parts = []
        retrieved_ids = []

        for item in retrieved:
            section_id = str(item["section_id"])
            retrieved_ids.append(section_id)

            evidence_parts.append(
                f"""
Section ID: {section_id}
Title: {item.get('title', '')}
Parent: {item.get('parent_title', '')}
Content:
{item.get('text', '')}
"""
            )

        evidence = "\n".join(evidence_parts)

        # Generate answer.
        start = time.time()

        raw_answer = generate_answer(
            question,
            evidence
        )

        latency_ms = (time.time() - start) * 1000

        parsed = parse_model_json(raw_answer)

        if parsed is None:
            invalid_json_ids.append(qid)
            parsed = {
                "answer": "",
                "section_ids": [],
                "insufficient_evidence": None
            }
        else:
            valid_json_count += 1

        answer_text = parsed.get("answer", "")
        citations = parsed.get("section_ids", [])
        insufficient = parsed.get("insufficient_evidence")

        # Basic output validation.
        if not isinstance(answer_text, str):
            answer_text = ""

        if not isinstance(citations, list):
            citations = []

        citations = [
            str(c).strip()
            for c in citations
            if isinstance(c, str)
        ]

        # Validate citations against retrieved evidence.
        retrieved_set = {
            section_id.upper()
            for section_id in retrieved_ids
        }

        citation_valid = (
            len(citations) <= MAX_CITATIONS
            and all(
                citation.upper() in retrieved_set
                for citation in citations
            )
        )

        if citation_valid and citations:
            valid_citation_count += 1

        record = {
            "question_id": qid,
            "question_text": question,
            "answer_text": answer_text,
            "cited_section_ids": citations,
            "insufficient_evidence": insufficient,
            "retrieved_section_ids": retrieved_ids,
            "citation_format_valid": citation_valid,
            "json_valid": parsed is not None,
            "latency_ms": round(latency_ms, 2),
            "raw_model_output": raw_answer
        }

        output_file.write(
            json.dumps(record, ensure_ascii=False) + "\n"
        )
        output_file.flush()

        results.append(record)

        print("Retrieved:", retrieved_ids)
        print("Answer:", answer_text)
        print("Citations:", citations)
        print("Insufficient evidence:", insufficient)
        print("Citation validation:", citation_valid)
        print(f"Generation time: {latency_ms:.0f} ms")


# --------------------------------------------------
# SUMMARY
# --------------------------------------------------

total = len(results)
elapsed = time.time() - start_all

print("\n" + "=" * 60)
print("EVALUATION SUMMARY")
print("=" * 60)

print(f"Total questions: {total}")
print(f"Valid JSON outputs: {valid_json_count}/{total}")
print(f"Invalid JSON outputs: {len(invalid_json_ids)}")
print(f"Valid retrieved citations: {valid_citation_count}/{total}")

if total:
    print(
        "JSON validity rate:",
        f"{valid_json_count / total * 100:.1f}%"
    )

    print(
        "Citation validation rate:",
        f"{valid_citation_count / total * 100:.1f}%"
    )

    print(
        "Average generation latency:",
        f"{sum(r['latency_ms'] for r in results) / total:.0f} ms"
    )

print(f"Total runtime: {elapsed:.1f} seconds")

if invalid_json_ids:
    print("Questions with invalid JSON:", invalid_json_ids)

print("\nResults saved to:")
print(OUTPUT_PATH)

print("\nEvaluation completed.")
