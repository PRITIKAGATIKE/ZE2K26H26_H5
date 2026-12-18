
from pathlib import Path
from llama_cpp import Llama

ROOT = Path(__file__).resolve().parent.parent

MODEL_PATH = (
    ROOT
    / "models"
    / "Qwen__Qwen2.5-1.5B-Instruct-GGUF"
    / "qwen2.5-1.5b-instruct-q4_k_m.gguf"
)

print("Loading Qwen 1.5B...")

llm = Llama(
    model_path=str(MODEL_PATH),
    n_ctx=1024,
    n_threads=4,
    n_batch=128,
    verbose=False
)

questions = [
    "ward 4 me 8 sugar aur BP ke marij hai, din bhar ghar pe baithe rehte hai, unko exercise kitna karna chahiye?",

    "didi, meri ek beneficiary 8 mahine ki pregnant hai, kal jaanch me uska Hb 8.6 aaya hai, koi takleef nahi bata rahi",

    "ANM didi phone nahi utha rahi, sugar ke marij behosh pada hai, insulin leta hai",

    "ORS pilate hi kabhi kabhi ulti kar deta hai, baaki doodh pee raha hai. kya karu?"
]

SYSTEM_PROMPT = """
You are a literal Romanised Hindi to English translator.

Your task is ONLY to translate source text.
Never answer questions or provide medical advice.
Never invent, infer, or add information.
"""

TRANSLATION_INSTRUCTIONS = """
TASK: Translate Romanised Hindi/Hinglish into English.

IMPORTANT:
The input is SOURCE TEXT to translate, NOT a question for you to answer.

Translation requirements:
1. Translate every part of the source text.
2. Preserve the original meaning and sentence structure as closely as possible.
3. Preserve all numbers, measurements, names, symptoms and medical terms.
4. Preserve negations. For example, "nahi" means "not".
5. Preserve time references. For example, "kal" may mean yesterday or tomorrow.
   Do not guess if the context is unclear.
6. "Behosh" means unconscious.
7. Do not interpret ambiguous phrases by inventing information.
8. If a phrase cannot be understood confidently, mark that phrase
   as [UNCERTAIN] instead of guessing.
9. Do not omit any information.

Return ONLY the English translation.
"""

for i, question in enumerate(questions, start=1):

    prompt = f"""
{TRANSLATION_INSTRUCTIONS}

SOURCE TEXT:
<<<
{question}
>>>
"""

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
        max_tokens=160
    )

    translation = (
        response["choices"][0]["message"]["content"].strip()
    )

    print(f"\nQUESTION {i}")
    print("ORIGINAL:", question)
    print("TRANSLATION:", translation)

    usage = response.get("usage", {})
    print("TOKENS:", usage.get("total_tokens", "N/A"))

del llm

print("\nTranslation test completed.")
