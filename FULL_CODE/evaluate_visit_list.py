
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

pred = pd.read_csv(ROOT / "submission" / "H5_visit_list.csv")
truth = pd.read_csv(ROOT / "data" / "dev_truth_visit_list.csv")
scope = pd.read_csv(ROOT / "data" / "dev_truth_visit_scope.csv")

keys = ["member_id", "due_item"]

# Restrict predictions to the exact development evaluation members.
scope_ids = set(scope["member_id"].astype(str))
pred = pred[pred["member_id"].astype(str).isin(scope_ids)].copy()

pred["priority"] = pred["priority"].astype(int)
truth["priority"] = truth["priority"].astype(int)

pred_keys = set(map(tuple, pred[keys].values))
truth_keys = set(map(tuple, truth[keys].values))

tp = pred_keys & truth_keys
fp = pred_keys - truth_keys
fn = truth_keys - pred_keys

precision = len(tp) / len(tp | fp) if (tp or fp) else 0
recall = len(tp) / len(tp | fn) if (tp or fn) else 0

f1 = (
    2 * precision * recall / (precision + recall)
    if precision + recall else 0
)

pred_priority = pred.set_index(keys)["priority"].to_dict()
truth_priority = truth.set_index(keys)["priority"].to_dict()

priority_correct = sum(
    pred_priority[k] == truth_priority[k] for k in tp
)
priority_accuracy = priority_correct / len(tp) if tp else 0

score = 0.6 * f1 + 0.4 * priority_accuracy

print("\nscope eval")
print(f"Development members:    {len(scope_ids)}")
print(f"Ground-truth rows:      {len(truth)}")
print(f"Predictions in scope:   {len(pred)}")
print(f"Correct member/item:    {len(tp)}")
print(f"False positives:        {len(fp)}")
print(f"Missed items:           {len(fn)}")
print(f"Precision:              {precision:.4f}")
print(f"Recall:                 {recall:.4f}")
print(f"F1:                     {f1:.4f}")
print(f"Priority accuracy:      {priority_accuracy:.4f}")
print(f"Weighted score:         {score:.4f}")

print("\nMissed Items")
for member, item in sorted(fn):
    print(f"MISSING: {member} | {item}")

print("\nFalse Positives")
for member, item in sorted(fp):
    print(f"EXTRA:   {member} | {item}")

print("\nPriority mismatches")
for key in sorted(tp):
    if pred_priority[key] != truth_priority[key]:
        print(
            f"{key[0]} | {key[1]} | "
            f"Expected {truth_priority[key]}, got {pred_priority[key]}"
        )
