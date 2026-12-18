
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CODE = ROOT / "FULL_CODE"

sys.path.insert(0, str(CODE))

from retriever import OurRetriever
from terminology_expander import TerminologyExpander


QUESTIONS = ROOT / "data" / "questions_dev.csv"
TRUTH = ROOT / "data" / "dev_truth.jsonl"
OUTPUT = ROOT / "data" / "processed" / "retrieval_diagnostic.json"


def main():
    print("Loading retriever...")
    retriever = OurRetriever()

    print("Loading terminology expander...")
    expander = TerminologyExpander()

    questions = pd.read_csv(QUESTIONS)

    truth = {}

    with open(TRUTH, "r", encoding="utf-8") as file:
        for line in file:
            item = json.loads(line)
            truth[item["question_id"]] = item

    report = []
    hits = {1: 0, 3: 0, 5: 0}

    for _, row in questions.iterrows():
        qid = str(row["question_id"]).strip()
        question = str(row["question_text"]).strip()

        expected = truth.get(qid, {}).get(
            "expected_section_ids", []
        )

        expanded = expander.expand(question)

        results = retriever.retrieve(
            question,
            top_k=10,
            candidate_k=25,
            keyword_question=expanded
        )

        ids = [
            result["section_id"]
            for result in results
        ]

        expected_upper = {
            str(x).upper() for x in expected
        }

        ranks = {}

        for section_id in expected_upper:
            for rank, retrieved_id in enumerate(ids, 1):
                if retrieved_id.upper() == section_id:
                    ranks[section_id] = rank
                    break

        for k in hits:
            if any(rank <= k for rank in ranks.values()):
                hits[k] += 1

        report.append({
            "question_id": qid,
            "question": question,
            "expected_sections": expected,
            "retrieved_sections": ids,
            "expected_ranks": ranks,
            "retrieved_details": [
                {
                    "section_id": r["section_id"],
                    "title": r["title"],
                    "rrf_score": r["rrf_score"],
                    "semantic_score": r["semantic_score"],
                    "bm25_score": r["bm25_score"],
                    "text": r["text"][:700]
                }
                for r in results
            ]
        })

        print(f"\n{qid}")
        print("Question:", question)
        print("Expected:", expected)
        print("Retrieved:", ids)
        print("Expected ranks:", ranks)

    total = len(report)

    print("\n" + "=" * 55)
    print("RETRIEVAL DIAGNOSTIC")
    print("=" * 55)

    for k, count in hits.items():
        print(
            f"Recall@{k}: {count}/{total} "
            f"({count / total:.3f})"
        )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    OUTPUT.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    print("\nSaved:", OUTPUT)


if __name__ == "__main__":
    main()
