
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from retriever import OurRetriever, tokenize

QUESTIONS_FILE = ROOT / "data" / "questions_dev.csv"
TRUTH_FILE = ROOT / "data" / "dev_truth.jsonl"

RRF_K = 60
CANDIDATE_K = 30


def load_truth():
    records = []

    with TRUTH_FILE.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                records.append(json.loads(line))

    return {x["question_id"].strip(): x for x in records}


def rank_fusion(semantic_order, keyword_order, semantic_weight):
    scores = {}

    for rank, idx in enumerate(semantic_order, start=1):
        idx = int(idx)
        scores[idx] = scores.get(idx, 0) + (
            semantic_weight / (RRF_K + rank)
        )

    for rank, idx in enumerate(keyword_order, start=1):
        idx = int(idx)
        scores[idx] = scores.get(idx, 0) + (
            1.0 / (RRF_K + rank)
        )

    return sorted(scores, key=scores.get, reverse=True)


def evaluate(name, rankings, expected):
    any_hits = {1: 0, 3: 0, 5: 0}
    full_hits = {1: 0, 3: 0, 5: 0}
    reciprocal_ranks = []

    for ranking, expected_ids in zip(rankings, expected):
        expected_ids = set(expected_ids)

        first_rank = next(
            (
                rank
                for rank, section_id in enumerate(ranking, 1)
                if section_id in expected_ids
            ),
            None
        )

        reciprocal_ranks.append(
            1 / first_rank if first_rank else 0
        )

        for k in any_hits:
            found = set(ranking[:k])

            if expected_ids.intersection(found):
                any_hits[k] += 1

            if expected_ids.issubset(found):
                full_hits[k] += 1

    total = len(expected)

    print(f"\n{name}")

    for k in any_hits:
        print(
            f"Any Recall@{k}: "
            f"{any_hits[k] / total:.3f} "
            f"({any_hits[k]}/{total})"
        )

        print(
            f"Full Coverage@{k}: "
            f"{full_hits[k] / total:.3f} "
            f"({full_hits[k]}/{total})"
        )

    print(
        "MRR:",
        f"{sum(reciprocal_ranks) / total:.3f}"
    )


def main():
    questions = pd.read_csv(QUESTIONS_FILE)
    truth = load_truth()
    retriever = OurRetriever()

    expected_records = []
    semantic_rankings = []
    keyword_rankings = []

    for _, row in questions.iterrows():
        qid = str(row["question_id"]).strip()
        question = str(row["question_text"]).strip()

        record = truth.get(qid)

        if record is None or not record["expected_section_ids"]:
            continue

        expected_records.append(record["expected_section_ids"])

        query_embedding = retriever.model.encode(
            ["query: " + question],
            convert_to_numpy=True,
            normalize_embeddings=True
        )[0]

        semantic_scores = retriever.embeddings @ query_embedding

        semantic_order = np.argsort(
            semantic_scores
        )[::-1][:CANDIDATE_K]

        keyword_scores = retriever.bm25.get_scores(
            tokenize(question)
        )

        keyword_order = np.argsort(
            keyword_scores
        )[::-1][:CANDIDATE_K]

        semantic_rankings.append(semantic_order)
        keyword_rankings.append(keyword_order)

    evaluate(
        "E5 ONLY",
        [
            [retriever.sections[int(i)]["section_id"] for i in r]
            for r in semantic_rankings
        ],
        expected_records
    )

    evaluate(
        "BM25 ONLY",
        [
            [retriever.sections[int(i)]["section_id"] for i in r]
            for r in keyword_rankings
        ],
        expected_records
    )

    for weight in [0.10, 0.25, 0.50, 1.0]:
        rankings = []

        for sem, kw in zip(semantic_rankings, keyword_rankings):
            fused = rank_fusion(sem, kw, weight)

            rankings.append([
                retriever.sections[int(i)]["section_id"]
                for i in fused
            ])

        evaluate(
            f"WEIGHTED RRF | E5={weight} | BM25=1.0",
            rankings,
            expected_records
        )


if __name__ == "__main__":
    main()
