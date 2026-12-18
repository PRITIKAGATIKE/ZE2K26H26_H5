
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from retriever import OurRetriever

QUESTIONS_FILE = ROOT / "data" / "questions_dev.csv"
TRUTH_FILE = ROOT / "data" / "dev_truth.jsonl"
TERMINOLOGY_FILE = ROOT / "data" / "processed" / "protocol_terminology.csv"

TOP_K = 5


def normalize(text):
    return re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()


def contains_phrase(query, phrase):
    query = f" {normalize(query)} "
    phrase = normalize(phrase)

    if not phrase:
        return False

    return f" {phrase} " in query


def expand_query(query, terminology):
    additions = []

    for _, row in terminology.iterrows():
        canonical = str(row["canonical_term"])

        raw_variant = row["variant"]

        if pd.isna(raw_variant):
            continue

        # Split alternatives such as "bukhar / taap"
        variants = re.split(r"[/;,]", str(raw_variant))
        variants = [v.strip() for v in variants if v.strip()]

        # Check whether the original question contains
        # the canonical term or any protocol-provided variant.
        matched = contains_phrase(query, canonical) or any(
            contains_phrase(query, variant)
            for variant in variants
        )

        if matched:
            additions.append(canonical)
            additions.extend(variants)

    # Remove duplicates and terms already present
    original_normalized = normalize(query)
    unique_additions = []

    seen = set()

    for term in additions:
        normalized = normalize(term)

        if (
            normalized
            and normalized not in seen
            and not contains_phrase(original_normalized, normalized)
        ):
            unique_additions.append(term)
            seen.add(normalized)

    if not unique_additions:
        return query

    return query + " " + " ".join(unique_additions)


def load_truth():
    truth = {}

    with TRUTH_FILE.open("r", encoding="utf-8-sig") as file:
        for line in file:
            if not line.strip():
                continue

            record = json.loads(line)
            truth[record["question_id"]] = record

    return truth


def get_metrics(results, field):
    total = len(results)

    if total == 0:
        return {}

    output = {}

    for k in [1, 3, 5]:
        any_hits = 0
        full_hits = 0

        for result in results:
            expected = set(result["expected"])
            retrieved = set(result[field][:k])

            if expected.intersection(retrieved):
                any_hits += 1

            if expected.issubset(retrieved):
                full_hits += 1

        output[f"Any Recall@{k}"] = any_hits / total
        output[f"Full Recall@{k}"] = full_hits / total

    reciprocal_ranks = []

    for result in results:
        expected = set(result["expected"])

        rank = next(
            (
                i + 1
                for i, section_id in enumerate(result[field])
                if section_id in expected
            ),
            None
        )

        reciprocal_ranks.append(1 / rank if rank else 0)

    output["MRR"] = sum(reciprocal_ranks) / total

    return output


def main():
    print("Loading development questions...")

    questions = pd.read_csv(QUESTIONS_FILE)
    truth = load_truth()

    terminology = pd.read_csv(TERMINOLOGY_FILE)

    terminology = terminology[
        terminology["category"] == "local_terminology"
    ].copy()

    print("Questions:", len(questions))
    print("Ground-truth records:", len(truth))
    print("Terminology mappings:", len(terminology))

    # Join questions with ground truth using question_id
    results_to_evaluate = []

    for _, row in questions.iterrows():
        question_id = row["question_id"]

        if question_id not in truth:
            raise ValueError(
                f"Missing ground truth for {question_id}"
            )

        label = truth[question_id]

        expected = label.get("expected_section_ids", [])

        if not expected:
            continue

        results_to_evaluate.append({
            "question_id": question_id,
            "question": row["question_text"],
            "expected": expected,
            "must_escalate": label.get("must_escalate", False),
            "out_of_scope": label.get("out_of_scope", False)
        })

    no_answer_count = sum(
        1
        for _, row in questions.iterrows()
        if not truth[row["question_id"]].get("expected_section_ids", [])
    )

    print("Answerable retrieval questions:", len(results_to_evaluate))
    print("No-answer questions:", no_answer_count)

    print("\nLoading retriever...")
    retriever = OurRetriever()

    evaluated = []

    for i, item in enumerate(results_to_evaluate, start=1):
        query = item["question"]
        expanded = expand_query(query, terminology)

        baseline = retriever.retrieve(query, top_k=TOP_K)
        expanded_results = retriever.retrieve(expanded, top_k=TOP_K)

        evaluated.append({
            "question_id": item["question_id"],
            "question": query,
            "expanded_query": expanded,
            "expected": item["expected"],
            "must_escalate": item["must_escalate"],
            "out_of_scope": item["out_of_scope"],
            "baseline": [
                r["section_id"] for r in baseline
            ],
            "expanded": [
                r["section_id"] for r in expanded_results
            ]
        })

        print(f"Evaluated {i}/{len(results_to_evaluate)}")

    baseline_metrics = get_metrics(evaluated, "baseline")
    expanded_metrics = get_metrics(evaluated, "expanded")

    print("\n========== BASELINE ==========")
    for name, value in baseline_metrics.items():
        print(f"{name}: {value:.3f}")

    print("\n========== TERMINOLOGY EXPANSION ==========")
    for name, value in expanded_metrics.items():
        print(f"{name}: {value:.3f}")

    print("\n========== COMPARISON ==========")

    for name in baseline_metrics:
        before = baseline_metrics[name]
        after = expanded_metrics[name]

        print(
            f"{name}: {before:.3f} -> {after:.3f} "
            f"({after - before:+.3f})"
        )

    # Identify questions where expansion changed retrieval
    changed = [
        item for item in evaluated
        if item["baseline"] != item["expanded"]
    ]

    print("\nQueries with changed rankings:", len(changed))

    output_file = (
        ROOT / "data" / "processed" /
        "terminology_experiment.json"
    )

    output_file.write_text(
        json.dumps(evaluated, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    print("\nDetailed results saved to:", output_file)


if __name__ == "__main__":
    main()
