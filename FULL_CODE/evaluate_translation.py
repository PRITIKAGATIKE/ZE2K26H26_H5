
import csv
import json
import time
from pathlib import Path
from llama_cpp import Llama

# --------------------------------------------------
# PATHS
# --------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent

MODEL_PATH = (
    ROOT
    / "models"
    / "Qwen__Qwen2.5-1.5B-Instruct-GGUF"
    / "qwen2.5-1.5b-instruct-q4_k_m.gguf"
)

INPUT_CSV = ROOT / "data" / "questions_dev.csv"

OUTPUT_JSONL = (
    ROOT / "data" / "processed" / "translation_evaluation.jsonl"
)

OUTPUT_CSV = (
    ROOT / "data" / "processed" / "translation_evaluation.csv"
)

# --------------------------------------------------
# TRANSLATION PROMPT
# --------------------------------------------------

SYSTEM_PROMPT = """
You are a careful multilingual Indian-language to English translator.

Translate the source text only.
Do not answer the question or provide medical advice.
Do not add information or interpret symptoms.
"""

TRANSLATION_PROMPT = """
Translate the following worker's question into English.

The input may contain:
- Romanised Hindi or Hinglish
- Marathi
- Devanagari text
- English medical abbreviations
- Mixed-language expressions

STRICT REQUIREMENTS:

1. Preserve every symptom and observation.
2. Preserve all numbers, ages, weights and measurements.
3. Preserve pregnancy duration and child age exactly.
4. Preserve negations such as nahi, nahi hai and no.
5. Preserve timings and durations.
6. Preserve medical abbreviations such as Hb, BP, ORS, ANC and MR-1.
7. Do not add medical advice.
8. Do not answer the question.
9. Do not guess ambiguous words. Mark them [UNCERTAIN].
10. Translate the complete source text, not just its main question.

Return ONLY the English translation.

SOURCE TEXT:
<<<
{question}
>>>
"""

# --------------------------------------------------
# LOAD QUESTIONS
# --------------------------------------------------

print("Reading development questions...")

questions = []

with open(INPUT_CSV, "r", encoding="utf-8-sig", newline="") as f:
    reader = csv.DictReader(f)

    required_columns = {"question_id", "question_text"}

    if not required_columns.issubset(reader.fieldnames or []):
        raise ValueError(
            "CSV must contain question_id and question_text columns."
        )

    for row in reader:
        questions.append({
            "question_id": row["question_id"].strip(),
            "original_question": row["question_text"].strip()
        })

print(f"Loaded {len(questions)} questions.")

if not questions:
    raise ValueError("No questions found.")

# --------------------------------------------------
# LOAD MODEL
# --------------------------------------------------

print("\nLoading Qwen 1.5B...")

llm = Llama(
    model_path=str(MODEL_PATH),
    n_ctx=2048,
    n_threads=4,
    n_batch=128,
    verbose=False
)

# --------------------------------------------------
# TRANSLATE ALL QUESTIONS
# --------------------------------------------------

OUTPUT_JSONL.parent.mkdir(parents=True, exist_ok=True)

results = []

print("\nStarting translation evaluation...\n")

for index, item in enumerate(questions, start=1):

    question_id = item["question_id"]
    original = item["original_question"]

    print(f"[{index}/{len(questions)}] Translating {question_id}")

    start_time = time.time()

    prompt = TRANSLATION_PROMPT.format(question=original)

    try:
        response = llm.create_chat_completion(
            messages=[
                {
                    "role": "system",
                    "content": SYSTEM_PROMPT
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=0.0,
            max_tokens=200
        )

        translation = (
            response["choices"][0]["message"]["content"] or ""
        ).strip()

        status = "success" if translation else "empty_translation"

    except Exception as e:
        translation = ""
        status = f"error: {str(e)}"

    latency = round(time.time() - start_time, 2)

    result = {
        "question_id": question_id,
        "original_question": original,
        "translated_question": translation,
        "translation_status": status,
        "latency_seconds": latency
    }

    results.append(result)

    print("Original:", original)
    print("English:", translation)
    print("Time:", latency, "seconds")
    print("-" * 70)

# --------------------------------------------------
# SAVE JSONL
# --------------------------------------------------

with open(OUTPUT_JSONL, "w", encoding="utf-8") as f:
    for result in results:
        f.write(json.dumps(result, ensure_ascii=False) + "\n")

# --------------------------------------------------
# SAVE CSV
# --------------------------------------------------

with open(OUTPUT_CSV, "w", encoding="utf-8-sig", newline="") as f:

    fieldnames = [
        "question_id",
        "original_question",
        "translated_question",
        "translation_status",
        "latency_seconds"
    ]

    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(results)

# --------------------------------------------------
# SUMMARY
# --------------------------------------------------

successful = sum(
    1 for r in results
    if r["translation_status"] == "success"
)

print("\n" + "=" * 60)
print("TRANSLATION EVALUATION COMPLETED")
print("=" * 60)

print(f"Total questions: {len(results)}")
print(f"Successful generations: {successful}")
print(f"Failed generations: {len(results) - successful}")

print("\nSaved files:")
print(OUTPUT_JSONL)
print(OUTPUT_CSV)

del llm

print("\nModel unloaded.")
