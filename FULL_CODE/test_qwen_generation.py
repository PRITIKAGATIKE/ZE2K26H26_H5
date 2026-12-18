

from pathlib import Path
import json
import time
from llama_cpp import Llama

MODEL_PATH = Path(
    "models/Qwen__Qwen2.5-1.5B-Instruct-GGUF/"
    "qwen2.5-1.5b-instruct-q4_k_m.gguf"
)

if not MODEL_PATH.exists():
    raise FileNotFoundError(f"Model not found: {MODEL_PATH}")

print("Loading Qwen2.5 1.5B...")
start = time.time()

llm = Llama(
    model_path=str(MODEL_PATH),
    n_ctx=2048,
    n_threads=4,
    verbose=False
)

print(f"Model loaded in {time.time() - start:.2f} seconds.")

protocol_evidence = """
Section ID: CHD-3.1
Title: Counting breaths and identifying fast breathing

Count the child's breaths for one full minute when the child is calm.

Fast breathing is:
- Under 2 months: 60 breaths/min or more
- 2 months up to 12 months: 50 breaths/min or more
- 12 months up to 5 years: 40 breaths/min or more

A child with cough or difficult breathing and fast breathing,
or chest indrawing or stridor when calm, must be referred.
"""

# Test a question that the supplied evidence cannot answer.
question = (
    "What medicine and dosage should I give a child with a cough?"
)

prompt = f"""
You are an assistant for a frontline health worker.

Answer using ONLY the supplied protocol evidence.
Do not add medical facts or recommendations from your own knowledge.
If the evidence does not answer the question, say that the protocol
does not provide enough information.

Return only valid JSON with these fields:
{{
  "answer": "short answer",
  "section_ids": ["section ID"],
  "insufficient_evidence": true
}}

Protocol evidence:
{protocol_evidence}

Question:
{question}
"""

print("\nGenerating answer...")
start = time.time()

response = llm.create_chat_completion(
    messages=[
        {
            "role": "system",
            "content": "Follow the instructions exactly. Do not invent facts."
        },
        {
            "role": "user",
            "content": prompt
        }
    ],
    temperature=0.1,
    max_tokens=250
)

elapsed = time.time() - start
answer = response["choices"][0]["message"]["content"]

print("\n----- QWEN OUTPUT -----")
print(answer)
print("-----------------------")
print(f"Generation time: {elapsed:.2f} seconds")

try:
    parsed = json.loads(answer)
    print("\nJSON format: VALID")
    print("Answer:", parsed.get("answer"))
    print("Section IDs:", parsed.get("section_ids"))
    print("Insufficient evidence:", parsed.get("insufficient_evidence"))

except json.JSONDecodeError:
    print("\nJSON format: INVALID — this will need handling.")
