import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

import pandas as pd
import psutil

CODE_DIR = Path(__file__).resolve().parent
ROOT_DIR = CODE_DIR.parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import evaluate  # noqa: E402
from generate_visit_list import generate as generate_visit_list  # noqa: E402
from inference_pipeline import (  # noqa: E402
    H5CompanionPipeline,
    MODEL_PATH,
    clean_text,
)
from retriever import MODEL_DIR as E5_MODEL_DIR  # noqa: E402


def dir_size_mb(path: Path) -> float:
    if path.is_file():
        return path.stat().st_size / (1024 * 1024)
    if not path.exists():
        return 0.0
    total = sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    return total / (1024 * 1024)


def get_peak_ram_mb() -> float:
    proc = psutil.Process(os.getpid())
    mem = proc.memory_info()
    peak_bytes = getattr(mem, "peak_wset", None) or mem.rss
    return round(peak_bytes / (1024 * 1024), 2)


def validate_submission_files(out_dir: Path, expected_qids: list[str]) -> None:
    answers_path = out_dir / evaluate.ANSWERS_FILE
    visit_path = out_dir / evaluate.VISIT_FILE
    footprint_path = out_dir / evaluate.FOOTPRINT_FILE

    answers = evaluate.load_answers(answers_path)
    missing_qids = [qid for qid in expected_qids if qid not in answers]
    if missing_qids:
        raise ValueError(f"Missing {len(missing_qids)} question IDs: {missing_qids[:5]}")
    if len(answers) != len(expected_qids):
        raise ValueError(f"Expected {len(expected_qids)} answers, got {len(answers)}")

    for qid, rec in answers.items():
        if len(rec["cited_section_ids"]) > evaluate.MAX_CITATIONS:
            raise ValueError(f"{qid} has > {evaluate.MAX_CITATIONS} citations")
        if len(rec["answer_text"]) > evaluate.MAX_ANSWER_CHARS:
            raise ValueError(f"{qid} exceeds {evaluate.MAX_ANSWER_CHARS} chars")

    visit_df = evaluate.load_visit_list(visit_path)
    if visit_df is None or len(visit_df) == 0:
        raise ValueError("H5_visit_list.csv is missing or empty")

    fp = json.loads(footprint_path.read_text(encoding="utf-8"))
    required_fp = {"model_names", "model_size_mb", "peak_ram_mb", "median_latency_ms_cpu", "offline"}
    if not required_fp.issubset(fp.keys()):
        raise ValueError(f"H5_footprint.json missing keys: {required_fp - set(fp.keys())}")
    if fp["offline"] is not True:
        raise ValueError("H5_footprint.json must report offline: true")

    print("\nSubmission schema & integrity checks PASSED.")


def main():
    parser = argparse.ArgumentParser(description="Generate and validate H5 submission artifacts.")
    parser.add_argument("--split", choices=["dev", "test"], default="test")
    parser.add_argument("--out", type=str, default=str(ROOT_DIR / "submission"))
    parser.add_argument("--skip-answers", action="store_true")
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    questions_file = ROOT_DIR / "data" / f"questions_{args.split}.csv"
    df = pd.read_csv(questions_file, encoding="utf-8-sig")
    expected_qids = [clean_text(q) for q in df["question_id"]]

    answers_path = out_dir / evaluate.ANSWERS_FILE

    if not args.skip_answers:
        print("=" * 65)
        print(f"GENERATING SUBMISSION FOR SPLIT: {args.split.upper()} ({len(df)} questions)")
        print("=" * 65)

        t_load = time.perf_counter()
        pipeline = H5CompanionPipeline(model_path=MODEL_PATH, load_llm=True)
        load_sec = time.perf_counter() - t_load
        print(f"Models loaded in {load_sec:.2f}s | Current Peak RAM: {get_peak_ram_mb()} MB")

        results = []
        latencies = []

        for idx, row in df.iterrows():
            qid = clean_text(row["question_id"])
            qtext = clean_text(row["question_text"])
            res = pipeline.answer(qid, qtext, return_details=False)
            results.append(res)
            latencies.append(float(res["latency_ms"]))
            if (idx + 1) % 10 == 0 or (idx + 1) == len(df):
                print(
                    f"[{idx + 1}/{len(df)}] {qid} | esc={res['escalate']} | "
                    f"ref={res['refused']} | cit={res['cited_section_ids']} | "
                    f"lat={res['latency_ms']:.1f}ms"
                )

        with answers_path.open("w", encoding="utf-8") as f:
            for rec in results:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    else:
        answers = evaluate.load_answers(answers_path)
        latencies = [float(a["latency_ms"]) for a in answers.values()]

    # Generate full-register visit list
    visit_path = out_dir / evaluate.VISIT_FILE
    generate_visit_list(output_path=visit_path, write_csv=True)

    # Measure footprint (load models if --skip-answers so peak_ram_mb & offline load are verified)
    if args.skip_answers:
        _ = H5CompanionPipeline(model_path=MODEL_PATH, load_llm=True)
    qwen_mb = dir_size_mb(MODEL_PATH.parent)
    e5_mb = dir_size_mb(E5_MODEL_DIR)
    total_model_mb = round(qwen_mb + e5_mb, 2)
    peak_ram_mb = get_peak_ram_mb()
    footprint_path = out_dir / evaluate.FOOTPRINT_FILE
    if args.skip_answers and footprint_path.exists():
        try:
            prev_fp = json.loads(footprint_path.read_text(encoding="utf-8"))
            if isinstance(prev_fp.get("peak_ram_mb"), (int, float)):
                peak_ram_mb = max(peak_ram_mb, float(prev_fp["peak_ram_mb"]))
        except Exception:
            pass
    median_lat_ms = round(statistics.median(latencies), 2) if latencies else 0.0

    footprint = {
        "model_names": [
            "Qwen2.5-1.5B-Instruct q4_k_m",
            "intfloat/multilingual-e5-small",
        ],
        "model_size_mb": total_model_mb,
        "peak_ram_mb": peak_ram_mb,
        "median_latency_ms_cpu": median_lat_ms,
        "offline": True,
    }
    footprint_path = out_dir / evaluate.FOOTPRINT_FILE
    footprint_path.write_text(json.dumps(footprint, indent=2) + "\n", encoding="utf-8")
    print("\nFootprint written:", footprint)

    validate_submission_files(out_dir, expected_qids)

    if args.split == "dev":
        truth_qs, vt, scope = evaluate.load_truth(ROOT_DIR / "data" / "dev_truth.jsonl")
        answers = evaluate.load_answers(answers_path)
        visit_pred = evaluate.load_visit_list(visit_path)
        report = evaluate.score(answers, visit_pred, truth_qs, vt, scope)
        report["median_latency_ms_reported"] = median_lat_ms
        report["footprint_reported"] = footprint
        (ROOT_DIR / "score.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print("\nDEV EVALUATION SCORE:")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
