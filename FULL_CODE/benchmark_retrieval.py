
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from retriever import OurRetriever

QUESTIONS_FILE = ROOT / "data" / "questions_dev.csv"
TRUTH_FILE = ROOT / "data" / "dev_truth.jsonl"

OUTPUT_DIR = ROOT / "data" / "processed"
OUTPUT_JSON = OUTPUT_DIR / "retrieval_diagnostics.json"
OUTPUT_CSV = OUTPUT_DIR / "retrieval_diagnostics.csv"


def load_truth():
    records = []

    with TRUTH_FILE.open(encoding="utf-8") as file:
        for line in file:
            if line.strip():
                records.append(json.loads(line))

    return {
        record["question_id"].strip(): record
        for record in records
    }


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    questions = pd.read_csv(QUESTIONS_FILE)
    truth = load_truth()

    retriever = OurRetriever()

    answerable_results = []
    no_answer_results = []
    all_results = []

    hits = {1: 0, 3: 0, 5: 0}
    full_coverage = {1: 0, 3: 0, 5: 0}
    reciprocal_ranks = []

    for _, row in questions.iterrows():

        question_id = str(row["question_id"]).strip()
        question = str(row["question_text"]).strip()

        expected = truth.get(question_id)

        if expected is None:
            print(f"WARNING: Missing truth for {question_id}")
            continue

        expected_ids = set(expected["expected_section_ids"])

        retrieved = retriever.retrieve(question, top_k=5)

        retrieved_ids = [
            item["section_id"] for item in retrieved
        ]

        ranks = {}

        for section_id in expected_ids:
            ranks[section_id] = (
                retrieved_ids.index(section_id) + 1
                if section_id in retrieved_ids
                else None
            )

        if expected_ids:
            first_rank = min(
                (rank for rank in ranks.values() if rank is not None),
                default=None
            )

            reciprocal_ranks.append(
                1 / first_rank if first_rank else 0
            )

            result_type = "ANSWERABLE"

            for k in hits:
                found = expected_ids.intersection(
                    retrieved_ids[:k]
                )

                if found:
                    hits[k] += 1

                if expected_ids.issubset(
                    set(retrieved_ids[:k])
                ):
                    full_coverage[k] += 1

            answerable_results.append({
                "question_id": question_id,
                "question": question,
                "expected_section_ids": sorted(expected_ids),
                "retrieved_section_ids": retrieved_ids,
                "section_ranks": ranks,
                "first_relevant_rank": first_rank
            })

        else:
            result_type = "NO_ANSWER"

            no_answer_results.append({
                "question_id": question_id,
                "question": question,
                "out_of_scope": expected.get("out_of_scope"),
                "must_escalate": expected.get("must_escalate"),
                "retrieved_section_ids": retrieved_ids
            })

        result = {
            "question_id": question_id,
            "question": question,
            "result_type": result_type,
            "expected_section_ids": sorted(expected_ids),
            "retrieved_section_ids": retrieved_ids,
            "section_ranks": ranks
        }

        all_results.append(result)

        print(f"\n{question_id} [{result_type}]")
        print("QUESTION:", question)
        print("EXPECTED:", sorted(expected_ids))
        print("RETRIEVED:", retrieved_ids)

        if expected_ids:
            print("SECTION RANKS:", ranks)

    total_answerable = len(answerable_results)
    total_no_answer = len(no_answer_results)

    if total_answerable == 0:
        raise ValueError("No answerable questions found.")

    print("\n========== RETRIEVAL DIAGNOSTICS ==========")

    print("Total evaluated:", len(all_results))
    print("Answerable questions:", total_answerable)
    print("No-answer questions:", total_no_answer)

    print("\n--- ANY-CORRECT-SECTION RECALL ---")

    for k, count in hits.items():
        print(
            f"Recall@{k}: "
            f"{count / total_answerable:.3f} "
            f"({count}/{total_answerable})"
        )

    print("\n--- ALL-EXPECTED-SECTIONS COVERAGE ---")

    for k, count in full_coverage.items():
        print(
            f"Full coverage@{k}: "
            f"{count / total_answerable:.3f} "
            f"({count}/{total_answerable})"
        )

    print(
        "\nMRR:",
        f"{sum(reciprocal_ranks) / total_answerable:.3f}"
    )

    print("\nNo-answer questions:", total_no_answer)

    OUTPUT_JSON.write_text(
        json.dumps(all_results, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    pd.DataFrame(all_results).to_csv(
        OUTPUT_CSV,
        index=False,
        encoding="utf-8-sig"
    )

    print("\nSaved detailed JSON:", OUTPUT_JSON)
    print("Saved diagnostic CSV:", OUTPUT_CSV)


if __name__ == "__main__":
    main()
