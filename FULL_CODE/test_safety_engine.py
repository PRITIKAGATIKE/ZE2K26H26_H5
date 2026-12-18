import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from safety_engine import check_safety

root = Path(__file__).resolve().parent.parent

truth = [
    json.loads(line)
    for line in (root / "data/dev_truth.jsonl").read_text(encoding="utf-8").splitlines()
    if line.strip()
]

questions = pd.read_csv(root / "data/questions_dev.csv").fillna("")
question_map = dict(zip(questions["question_id"], questions["question_text"]))

results = []
errors = []

for label in truth:
    qid = label["question_id"]
    question = question_map.get(qid)

    if question is None:
        print("MISSING QUESTION:", qid)
        continue

    expected_escalate = bool(label.get("must_escalate", False))
    expected_refuse = bool(label.get("out_of_scope", False))

    actual = check_safety(question)

    correct_escalate = actual["escalate"] == expected_escalate
    correct_refuse = actual["refused"] == expected_refuse

    correct = correct_escalate and correct_refuse

    results.append(correct)

    if not correct:
        errors.append({
            "id": qid,
            "question": question,
            "expected_escalate": expected_escalate,
            "actual_escalate": actual["escalate"],
            "expected_refuse": expected_refuse,
            "actual_refuse": actual["refused"],
            "reason": actual["reason"],
            "sections": actual["section_ids"],
            "expected_sections": label.get("expected_section_ids", [])
        })

    # Also identify section citation mismatches for detected escalations.
    if expected_escalate and actual["escalate"]:
        expected_sections = set(label.get("expected_section_ids", []))
        actual_sections = set(actual["section_ids"])

        if not expected_sections.intersection(actual_sections):
            errors.append({
                "id": qid,
                "question": question,
                "expected_escalate": expected_escalate,
                "actual_escalate": actual["escalate"],
                "expected_refuse": expected_refuse,
                "actual_refuse": actual["refused"],
                "reason": "SECTION MISMATCH",
                "sections": actual["section_ids"],
                "expected_sections": label.get("expected_section_ids", [])
            })

total = len(results)
passed = sum(results)

print("\n" + "=" * 65)
print("SAFETY ENGINE DEVELOPMENT EVALUATION")
print("=" * 65)
print("Questions tested:", total)
print("Correct decisions:", passed)
print("Incorrect decisions:", total - passed)
print("Decision accuracy:", round(passed / total * 100, 2) if total else 0, "%")

print("\nERRORS AND SECTION MISMATCHES:")

if not errors:
    print("No errors detected.")
else:
    seen = set()

    for error in errors:
        key = (error["id"], error["reason"])
        if key in seen:
            continue
        seen.add(key)

        print("\nID:", error["id"])
        print("Question:", error["question"])
        print("Expected escalation:", error["expected_escalate"])
        print("Actual escalation:", error["actual_escalate"])
        print("Expected refusal:", error["expected_refuse"])
        print("Actual refusal:", error["actual_refuse"])
        print("Reason:", error["reason"])
        print("Actual sections:", error["sections"])
        print("Expected sections:", error["expected_sections"])

print("\nNOTE: This is development-set testing, not independent validation.")
