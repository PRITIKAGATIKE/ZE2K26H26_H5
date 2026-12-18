
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent

sys.path.insert(
    0,
    str(Path(__file__).resolve().parent)
)

from retriever import OurRetriever
from terminology_expander import TerminologyExpander


QUESTIONS_FILE = ROOT / "data" / "questions_dev.csv"
TRUTH_FILE = ROOT / "data" / "dev_truth.jsonl"

TOP_K = 5


def load_truth():

    truth = {}

    with TRUTH_FILE.open(
        "r",
        encoding="utf-8-sig"
    ) as file:

        for line in file:

            if line.strip():

                item = json.loads(line)

                truth[item["question_id"]] = item

    return truth


def calculate_metrics(results, field):

    total = len(results)

    if total == 0:
        return {}

    metrics = {}

    for k in [1, 3, 5]:

        any_hits = 0
        full_hits = 0

        for item in results:

            expected = set(item["expected"])
            retrieved = set(item[field][:k])

            if expected & retrieved:
                any_hits += 1

            if expected.issubset(retrieved):
                full_hits += 1

        metrics[f"Any Recall@{k}"] = any_hits / total
        metrics[f"Full Recall@{k}"] = full_hits / total

    reciprocal_ranks = []

    for item in results:

        expected = set(item["expected"])

        rank = next(
            (
                index + 1
                for index, section in enumerate(item[field])
                if section in expected
            ),
            None
        )

        reciprocal_ranks.append(
            1 / rank if rank else 0
        )

    metrics["MRR"] = sum(reciprocal_ranks) / total

    return metrics


def main():

    print("Loading development questions...")

    questions = pd.read_csv(QUESTIONS_FILE)
    truth = load_truth()

    print("Questions:", len(questions))
    print("Ground-truth records:", len(truth))

    print("\nLoading terminology expander...")

    expander = TerminologyExpander()

    print("\nLoading retriever...")

    retriever = OurRetriever()

    results = []

    for i, (_, row) in enumerate(
        questions.iterrows(),
        start=1
    ):

        question_id = row["question_id"]
        question = row["question_text"]

        if question_id not in truth:
            raise ValueError(
                f"Missing ground truth for {question_id}"
            )

        label = truth[question_id]

        expected = label.get(
            "expected_section_ids",
            []
        )

        if not expected:
            continue

        expanded = expander.expand(question)

        baseline = retriever.retrieve(
            question,
            top_k=TOP_K
        )

        selective = retriever.retrieve(
            question,
            top_k=TOP_K,
            keyword_question=expanded
        )

        results.append({
            "question_id": question_id,
            "question": question,
            "expanded_query": expanded,
            "expected": expected,
            "baseline": [
                item["section_id"]
                for item in baseline
            ],
            "selective": [
                item["section_id"]
                for item in selective
            ]
        })

        print(
            f"Evaluated {i}/{len(questions)}"
        )

    baseline_metrics = calculate_metrics(
        results,
        "baseline"
    )

    selective_metrics = calculate_metrics(
        results,
        "selective"
    )

    print("\n========== BASELINE ==========")

    for key, value in baseline_metrics.items():
        print(f"{key}: {value:.3f}")

    print("\n========== SELECTIVE EXPANSION ==========")

    for key, value in selective_metrics.items():
        print(f"{key}: {value:.3f}")

    print("\n========== COMPARISON ==========")

    for key in baseline_metrics:

        before = baseline_metrics[key]
        after = selective_metrics[key]

        print(
            f"{key}: {before:.3f} -> {after:.3f} "
            f"({after - before:+.3f})"
        )

    changed = [
        item
        for item in results
        if item["baseline"] != item["selective"]
    ]

    print("\nChanged rankings:", len(changed))

    output = (
        ROOT / "data" / "processed" /
        "selective_expansion.json"
    )

    output.write_text(
        json.dumps(
            results,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\nDetailed results:", output)


if __name__ == "__main__":
    main()
