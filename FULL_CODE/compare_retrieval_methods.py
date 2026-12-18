

import json
import sys
from pathlib import Path

import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from retriever import OurRetriever, tokenize

QUESTIONS_FILE = ROOT / "data" / "questions_dev.csv"
TRUTH_FILE = ROOT / "data" / "dev_truth.jsonl"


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


def evaluate_method(name, rankings, expected_records):
    hits = {1: 0, 3: 0, 5: 0}
    full_hits = {1: 0, 3: 0, 5: 0}
    reciprocal_ranks = []

    for ranking, expected_ids in zip(rankings, expected_records):
        expected_ids = set(expected_ids)

        first_rank = next(
            (
                rank
                for rank, section_id in enumerate(ranking, start=1)
                if section_id in expected_ids
            ),
            None
        )

        reciprocal_ranks.append(
            1 / first_rank if first_rank else 0
        )

        for k in hits:
            found = set(ranking[:k])

            if expected_ids.intersection(found):
                hits[k] += 1

            if expected_ids.issubset(found):
                full_hits[k] += 1

    total = len(reciprocal_ranks)

    print(f"\n========== {name} ==========")

    for k in hits:
        print(
            f"Any Recall@{k}: "
            f"{hits[k] / total:.3f} ({hits[k]}/{total})"
        )

        print(
            f"Full Coverage@{k}: "
            f"{full_hits[k] / total:.3f} "
            f"({full_hits[k]}/{total})"
        )

    print("MRR:", f"{sum(reciprocal_ranks) / total:.3f}")


def main():
    questions = pd.read_csv(QUESTIONS_FILE)
    truth = load_truth()

    retriever = OurRetriever()

    semantic_rankings = []
    keyword_rankings = []
    rrf_rankings = []
    expected_records = []

    misses = []

    for _, row in questions.iterrows():
        question_id = str(row["question_id"]).strip()
        question = str(row["question_text"]).strip()

        expected = truth.get(question_id)

        if expected is None:
            continue

        expected_ids = expected["expected_section_ids"]

        if not expected_ids:
            continue

        expected_records.append(expected_ids)

        # E5 semantic ranking
        query_embedding = retriever.model.encode(
            ["query: " + question],
            convert_to_numpy=True,
            normalize_embeddings=True
        )[0]

        semantic_scores = retriever.embeddings @ query_embedding

        semantic_order = np.argsort(
            semantic_scores
        )[::-1][:5]

        semantic_ids = [
            retriever.sections[int(i)]["section_id"]
            for i in semantic_order
        ]

        # BM25 keyword ranking
        keyword_scores = retriever.bm25.get_scores(
            tokenize(question)
        )

        keyword_order = np.argsort(
            keyword_scores
        )[::-1][:5]

        keyword_ids = [
            retriever.sections[int(i)]["section_id"]
            for i in keyword_order
        ]

        # Existing hybrid RRF ranking
        hybrid_results = retriever.retrieve(
            question,
            top_k=5
        )

        hybrid_ids = [
            item["section_id"]
            for item in hybrid_results
        ]

        semantic_rankings.append(semantic_ids)
        keyword_rankings.append(keyword_ids)
        rrf_rankings.append(hybrid_ids)

        expected_set = set(expected_ids)

        # Record BM25 failures
        if not expected_set.issubset(set(keyword_ids)):
            misses.append({
                "question_id": question_id,
                "question": question,
                "expected": expected_ids,
                "semantic": semantic_ids,
                "bm25": keyword_ids,
                "rrf": hybrid_ids
            })

    print("\nANSWERABLE QUESTIONS:", len(expected_records))

    evaluate_method(
        "E5 SEMANTIC ONLY",
        semantic_rankings,
        expected_records
    )

    evaluate_method(
        "BM25 KEYWORD ONLY",
        keyword_rankings,
        expected_records
    )

    evaluate_method(
        "CURRENT HYBRID RRF",
        rrf_rankings,
        expected_records
    )

    print("\n========== BM25 FAILURE ANALYSIS ==========")

    for item in misses:
        print("\nID:", item["question_id"])
        print("QUESTION:", item["question"])
        print("EXPECTED:", item["expected"])
        print("E5:", item["semantic"])
        print("BM25:", item["bm25"])
        print("RRF:", item["rrf"])


if __name__ == "__main__":
    main()
