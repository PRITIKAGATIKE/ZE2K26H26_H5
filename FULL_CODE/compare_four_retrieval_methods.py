
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "FULL_CODE"))

from retriever import OurRetriever, tokenize

DATA = ROOT / "data"
QUESTIONS_FILE = DATA / "questions_dev.csv"
TRUTH_FILE = DATA / "dev_truth.jsonl"
TERMINOLOGY_FILE = DATA / "processed" / "protocol_terminology.csv"
OUTPUT_FILE = DATA / "processed" / "four_method_comparison.json"


def normalize(text):
    return " ".join(tokenize(str(text)))


def contains_phrase(text, phrase):
    text = normalize(text)
    phrase = normalize(phrase)

    if not phrase:
        return False

    return re.search(
        r"(?<!\w)" + re.escape(phrase) + r"(?!\w)",
        text,
        flags=re.UNICODE
    ) is not None


def expand_query(query, terminology):
    additions = []

    for _, row in terminology.iterrows():
        canonical = str(row.get("canonical_term", "")).strip()
        variants = row.get("variant", "")

        if not canonical or pd.isna(variants):
            continue

        for variant in re.split(r"[/;,]", str(variants)):
            variant = variant.strip()

            if variant and contains_phrase(query, variant):
                additions.append(canonical)
                break

    result = query

    for term in additions:
        if not contains_phrase(result, term):
            result += " " + term

    return result


def load_truth():
    truth = {}

    with open(TRUTH_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                item = json.loads(line)
                truth[item["question_id"]] = item

    return truth


def get_expected_ids(item):
    for key in (
        "expected_section_ids",
        "section_ids",
        "expected_sections"
    ):
        value = item.get(key)

        if value:
            if isinstance(value, str):
                return {value}
            return set(value)

    return set()


def retrieve_bm25(retriever, query, top_k=5):
    scores = retriever.bm25.get_scores(tokenize(query))

    ranked_indices = np.argsort(scores)[::-1][:top_k]

    return [
        retriever.sections[int(index)]["section_id"]
        for index in ranked_indices
    ]


def retrieve_hybrid(retriever, query, top_k=5):
    results = retriever.retrieve(query, top_k=top_k)

    return [
        result["section_id"]
        for result in results
    ]


def calculate_metrics(records, method):
    answerable = [r for r in records if r["expected"]]

    if not answerable:
        return {}

    any_hits = {1: 0, 3: 0, 5: 0}
    full_hits = {1: 0, 3: 0, 5: 0}
    reciprocal_ranks = []

    for record in answerable:
        ranked = record[method]
        expected = set(record["expected"])

        first_rank = None

        for i, section_id in enumerate(ranked, start=1):
            if section_id in expected:
                first_rank = i
                break

        reciprocal_ranks.append(
            1 / first_rank if first_rank else 0
        )

        for k in (1, 3, 5):
            retrieved = set(ranked[:k])

            if retrieved.intersection(expected):
                any_hits[k] += 1

            if expected.issubset(retrieved):
                full_hits[k] += 1

    total = len(answerable)

    return {
        "Any Recall@1": any_hits[1] / total,
        "Any Recall@3": any_hits[3] / total,
        "Any Recall@5": any_hits[5] / total,
        "Full Recall@1": full_hits[1] / total,
        "Full Recall@3": full_hits[3] / total,
        "Full Recall@5": full_hits[5] / total,
        "MRR": sum(reciprocal_ranks) / total,
        "Questions evaluated": total
    }


def main():
    print("Loading questions, truth and terminology...")

    questions = pd.read_csv(QUESTIONS_FILE)
    truth = load_truth()

    terminology = pd.read_csv(TERMINOLOGY_FILE)
    terminology = terminology[
        terminology["category"] == "local_terminology"
    ]

    print("Loading retriever...")
    retriever = OurRetriever()

    records = []

    for index, question in questions.iterrows():
        qid = question["question_id"]
        query = str(question["question_text"])

        expected = get_expected_ids(truth.get(qid, {}))
        expanded = expand_query(query, terminology)

        record = {
            "question_id": qid,
            "query": query,
            "expanded_query": expanded,
            "expected": sorted(expected)
        }

        record["bm25"] = retrieve_bm25(retriever, query)
        record["bm25_expanded"] = retrieve_bm25(
            retriever, expanded
        )
        record["hybrid"] = retrieve_hybrid(retriever, query)
        record["hybrid_expanded"] = retrieve_hybrid(
            retriever, expanded
        )

        records.append(record)

        print(f"Evaluated {index + 1}/{len(questions)}")

    methods = [
        "bm25",
        "bm25_expanded",
        "hybrid",
        "hybrid_expanded"
    ]

    summary = {
        method: calculate_metrics(records, method)
        for method in methods
    }

    print("\n========== FOUR-WAY COMPARISON ==========")

    for method in methods:
        print(f"\n{method.upper()}")

        for metric, value in summary[method].items():
            if isinstance(value, float):
                print(f"{metric}: {value:.3f}")
            else:
                print(f"{metric}: {value}")

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(
            {
                "summary": summary,
                "details": records
            },
            f,
            indent=2,
            ensure_ascii=False
        )

    print(f"\nSaved detailed results to: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()

