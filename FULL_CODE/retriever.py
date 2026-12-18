import hashlib
import json
import re
import time
from pathlib import Path

import numpy as np
import torch
from rank_bm25 import BM25Okapi
from sentence_transformers import SentenceTransformer


ROOT = Path(__file__).resolve().parent.parent

SECTION_FILE = ROOT / "data" / "processed" / "protocol_sections.json"
MODEL_DIR = ROOT / "models" / "intfloat__multilingual-e5-small"
INDEX_DIR = ROOT / "data" / "processed" / "retrieval_index"

RRF_K = 60

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "to", "of",
    "in", "on", "at", "for", "with", "and", "or", "if", "not", "do", "does",
    "did", "can", "should", "what", "when", "how", "many", "much", "which",
    "hai", "hain", "ho", "ka", "ki", "ke", "ko", "se", "me", "mein", "pe",
    "par", "aur", "ya", "kya", "kab", "kaise", "kitna", "kitni", "kitne",
    "karu", "kare", "karein", "dena", "deni", "lena", "leni", "didi", "sir",
    "madam", "ji", "ek", "meri", "mera", "mere", "unka", "unki", "unke",
    "abhi", "kal", "aaj", "bhai", "behen", "wo", "ye", "yah", "bhi", "to",
    "nahi", "na", "tha", "thi", "the", "raha", "rahi", "rahe", "hua", "hui",
    "gaya", "gayi", "gaye", "baat", "poochni", "ward", "beneficiary", "karke",
    "bol", "bata", "batao", "aa", "aata", "aati", "aaye", "aaya", "pehle",
    "baad", "koi", "takleef", "dikkat", "theek", "ghar", "khel",
}

VISIT_LIST_INTENT_PATTERN = re.compile(
    r"\b(?:visit\s*list|due\s*list|daily\s*list|overdue|grace\s*period|grace_days|"
    r"priority\s*1|priority\s*2|priority\s*3|priority|due_today|due_this_week|"
    r"register|block\s*rule|hrp-followup|muac-check|bp-followup|sugar-followup)\b",
    re.IGNORECASE,
)

NAMED_PROTOCOL_ENTITIES = {
    "bcg", "hepb", "opv", "penta", "pentavalent", "rvv", "fipv", "pcv",
    "mr", "dpt", "hpv", "td", "ors", "zinc", "muac", "jssk", "pmsma",
    "hbnc", "hbyc", "cbac", "sncu", "nrc", "ifa", "albendazole", "calcium",
    "folic", "vitamin", "je", "lmp", "edd",
}


def tokenize(text):
    """Unicode-aware tokenizer for English, Hindi, Marathi and other scripts."""
    return re.findall(
        r"[^\W_]+",
        str(text).casefold(),
        flags=re.UNICODE,
    )


def meaningful_tokens(text):
    return {
        tok for tok in tokenize(text)
        if len(tok) >= 2 and tok not in STOPWORDS
    }


class OurRetriever:

    def __init__(self):
        torch.set_num_threads(4)

        self.sections = json.loads(
            SECTION_FILE.read_text(encoding="utf-8")
        )
        if not self.sections:
            raise ValueError("No protocol sections found.")

        self.model = SentenceTransformer(
            str(MODEL_DIR),
            device="cpu",
            local_files_only=True,
        )

        self.documents = [
            (
                section["section_id"] + " " +
                section["title"] + " " +
                str(section.get("parent_title") or "") + " " +
                section["text"]
            )
            for section in self.sections
        ]

        self.doc_tokens = [
            tokenize(document) for document in self.documents
        ]
        self.doc_token_sets = [
            meaningful_tokens(document) for document in self.documents
        ]
        self.title_token_sets = [
            meaningful_tokens(f"{section['title']} {section.get('parent_title') or ''}")
            for section in self.sections
        ]
        self.bm25 = BM25Okapi(self.doc_tokens)

        INDEX_DIR.mkdir(parents=True, exist_ok=True)
        self.embedding_file = INDEX_DIR / "e5_embeddings.npy"
        self.metadata_file = INDEX_DIR / "e5_embeddings_metadata.json"

        self.content_hash = self._get_content_hash()
        self.embeddings = self._load_or_create_embeddings()

    def _get_content_hash(self):
        """Fingerprint the exact indexed document content."""
        content = json.dumps(
            self.documents,
            ensure_ascii=False,
            sort_keys=True,
        )
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def _create_embeddings(self):
        print("\nCreating fresh E5 embeddings...")
        passages = ["passage: " + doc for doc in self.documents]
        embeddings = self.model.encode(
            passages,
            batch_size=16,
            show_progress_bar=True,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        embeddings = np.asarray(embeddings, dtype=np.float32)
        np.save(self.embedding_file, embeddings)

        metadata = {
            "content_hash": self.content_hash,
            "section_count": len(self.sections),
            "embedding_dimension": int(embeddings.shape[1]),
            "model": str(MODEL_DIR),
        }
        self.metadata_file.write_text(
            json.dumps(metadata, indent=2),
            encoding="utf-8",
        )
        print("Fresh embeddings saved.")
        return embeddings

    def _load_or_create_embeddings(self):
        if not self.embedding_file.exists() or not self.metadata_file.exists():
            print("Embedding cache not found or incomplete. Rebuilding.")
            return self._create_embeddings()

        try:
            metadata = json.loads(
                self.metadata_file.read_text(encoding="utf-8")
            )
            embeddings = np.load(self.embedding_file)
            valid = (
                metadata.get("content_hash") == self.content_hash
                and metadata.get("section_count") == len(self.sections)
                and embeddings.ndim == 2
                and embeddings.shape[0] == len(self.sections)
                and embeddings.shape[1] == metadata.get("embedding_dimension")
            )
            if valid:
                print("Embedding cache verified. Loading existing embeddings.")
                return embeddings.astype(np.float32)
            print("Embedding cache is outdated. Rebuilding.")
        except Exception as exc:
            print(f"Could not validate embedding cache: {exc}")
            print("Rebuilding embedding cache.")

        return self._create_embeddings()

    def _hybrid_rank(
        self,
        semantic_query,
        keyword_query,
        candidate_k=20,
        semantic_weight=0.25,
        bm25_weight=1.0,
        include_esc=False,
        timings_out=None,
    ):
        t_emb0 = time.perf_counter()
        query_embedding = self.model.encode(
            ["query: " + semantic_query],
            convert_to_numpy=True,
            normalize_embeddings=True,
        )[0]

        semantic_scores = self.embeddings @ query_embedding
        semantic_order = np.argsort(semantic_scores)[::-1][:candidate_k]
        emb_ms = (time.perf_counter() - t_emb0) * 1000.0

        t_bm0 = time.perf_counter()
        bm25_tokens = tokenize(keyword_query)
        keyword_scores = self.bm25.get_scores(bm25_tokens)

        # Only include sections with positive BM25 score in lexical ranking
        positive_indices = [
            int(i) for i in np.argsort(keyword_scores)[::-1]
            if keyword_scores[i] > 0
        ][:candidate_k]
        bm25_ms = (time.perf_counter() - t_bm0) * 1000.0

        t_rank0 = time.perf_counter()

        fused_scores = {}
        for rank, index in enumerate(semantic_order, start=1):
            idx = int(index)
            fused_scores[idx] = (
                fused_scores.get(idx, 0.0)
                + semantic_weight / (RRF_K + rank)
            )

        for rank, idx in enumerate(positive_indices, start=1):
            fused_scores[idx] = (
                fused_scores.get(idx, 0.0)
                + bm25_weight / (RRF_K + rank)
            )

        # Lexical overlap diagnostics against expanded query
        q_tokens = meaningful_tokens(keyword_query)
        visit_intent = bool(VISIT_LIST_INTENT_PATTERN.search(keyword_query))

        max_bm25 = float(np.max(keyword_scores)) if len(keyword_scores) else 0.0
        q_entities = q_tokens & NAMED_PROTOCOL_ENTITIES

        adjusted_scores = {}
        lexical_hits_map = {}
        for idx, base_rrf in fused_scores.items():
            sec = self.sections[idx]
            sid = sec["section_id"].upper()
            overlap = len(q_tokens & self.doc_token_sets[idx])
            title_overlap = len(q_tokens & self.title_token_sets[idx])
            entity_overlap = len(q_entities & self.doc_token_sets[idx])
            lexical_hits_map[idx] = overlap

            bm25_norm = (float(keyword_scores[idx]) / max_bm25) if max_bm25 > 0 else 0.0
            # Combine RRF with normalized BM25 magnitude, title alignment, and named entity match
            entity_hits = q_entities & self.doc_token_sets[idx]
            title_entity_hits = q_entities & self.title_token_sets[idx]
            score = (
                base_rrf
                + 0.014 * bm25_norm
                + 0.004 * min(title_overlap, 4)
                + 0.015 * min(len(entity_hits), 2)
                + 0.012 * min(len(title_entity_hits), 2)
            )
            if sid.startswith("VIS-"):
                score *= 1.20 if visit_intent else 0.65
            elif not include_esc and (sid.startswith("ESC-") or sid.startswith("SCP-")):
                score *= 0.50

            adjusted_scores[idx] = score

        ranked = sorted(
            adjusted_scores,
            key=adjusted_scores.get,
            reverse=True,
        )

        results = []
        for idx in ranked:
            section = self.sections[idx]
            results.append({
                "section_id": section["section_id"],
                "title": section["title"],
                "parent_id": section["parent_id"],
                "parent_title": section.get("parent_title", ""),
                "source_file": section["source_file"],
                "text": section["text"],
                "rrf_score": float(fused_scores[idx]),
                "adjusted_score": float(adjusted_scores[idx]),
                "semantic_score": float(semantic_scores[idx]),
                "bm25_score": float(keyword_scores[idx]),
                "lexical_hits": int(lexical_hits_map[idx]),
            })
        rank_ms = (time.perf_counter() - t_rank0) * 1000.0
        if timings_out is not None:
            timings_out["embedding_ms"] = timings_out.get("embedding_ms", 0.0) + emb_ms
            timings_out["bm25_ms"] = timings_out.get("bm25_ms", 0.0) + bm25_ms
            timings_out["ranking_ms"] = timings_out.get("ranking_ms", 0.0) + rank_ms
        return results

    def retrieve(
        self,
        question,
        top_k=5,
        candidate_k=15,
        keyword_question=None,
    ):
        """
        Hybrid retrieval (compatible with existing scripts).

        Semantic E5 uses the original question.
        BM25 receives the terminology-expanded keyword_question.
        RRF combines both rankings while preserving diagnostic scores.
        """
        bm25_query = keyword_question if keyword_question else question
        results = self._hybrid_rank(
            semantic_query=question,
            keyword_query=bm25_query,
            candidate_k=max(candidate_k, 20),
        )
        return results[:top_k]

    def _is_evidence_strong(self, candidates):
        if not candidates:
            return False
        top = candidates[0]
        max_sem = max(c["semantic_score"] for c in candidates[:3])

        if top["bm25_score"] >= 8.0 and top["lexical_hits"] >= 3 and max_sem >= 0.78:
            return True
        if top["bm25_score"] >= 12.0 and top["lexical_hits"] >= 2 and max_sem >= 0.76:
            return True
        return False

    def _is_evidence_sufficient(self, candidates):
        if not candidates:
            return False
        max_bm25 = max(c["bm25_score"] for c in candidates[:3])
        max_sem = max(c["semantic_score"] for c in candidates[:3])
        max_lex = max(c["lexical_hits"] for c in candidates[:3])
        return (max_bm25 > 0 and max_lex >= 1) or (max_sem >= 0.76)

    def retrieve_with_evidence(
        self,
        question,
        expander,
        top_k=4,
        candidate_k=25,
    ):
        """
        Unified hybrid retrieval + relevance filtering + single-pass corrective retrieval.
        Returns (selected_sections, diagnostics).
        """
        stage_timings = {"expansion_ms": 0.0, "embedding_ms": 0.0, "bm25_ms": 0.0, "ranking_ms": 0.0}
        t_exp = time.perf_counter()
        expanded = expander.expand(question)
        gloss = expander.gloss(question)
        stage_timings["expansion_ms"] = round((time.perf_counter() - t_exp) * 1000.0, 2)

        initial = self._hybrid_rank(
            semantic_query=question,
            keyword_query=expanded,
            candidate_k=candidate_k,
            timings_out=stage_timings,
        )
        filtered = [
            item for item in initial
            if item["section_id"].upper() != "ESC-1.1"
        ]

        corrective_triggered = False
        final_candidates = filtered

        if not self._is_evidence_strong(filtered[:top_k]):
            corrective_triggered = True
            # Reformulate query using English gloss + expanded terms for both E5 and BM25
            reformulated_sem = f"{gloss}. {question}" if gloss else expanded
            reformulated_kw = f"{expanded} {gloss}".strip()
            retry = self._hybrid_rank(
                semantic_query=reformulated_sem,
                keyword_query=reformulated_kw,
                candidate_k=max(candidate_k, 30),
                semantic_weight=0.45,
                bm25_weight=1.0,
                include_esc=False,
                timings_out=stage_timings,
            )
            retry_filtered = [
                item for item in retry
                if item["section_id"].upper() != "ESC-1.1"
            ]

            # Merge initial + corrective candidates keeping best adjusted score per section
            merged = {}
            for item in filtered[:10]:
                sid = item["section_id"]
                merged[sid] = item
            for item in retry_filtered[:10]:
                sid = item["section_id"]
                if sid not in merged or item["adjusted_score"] > merged[sid]["adjusted_score"]:
                    merged[sid] = item

            final_candidates = sorted(
                merged.values(),
                key=lambda x: x["adjusted_score"],
                reverse=True,
            )

        selected = final_candidates[:top_k]
        sufficient = self._is_evidence_sufficient(selected)

        diagnostics = {
            "original_query": question,
            "expanded_query": expanded,
            "gloss": gloss,
            "corrective_triggered": corrective_triggered,
            "sufficient_evidence": sufficient,
            "selected_ids": [c["section_id"] for c in selected],
            "top_semantic_score": selected[0]["semantic_score"] if selected else 0.0,
            "top_bm25_score": selected[0]["bm25_score"] if selected else 0.0,
            "top_rrf_score": selected[0]["rrf_score"] if selected else 0.0,
            "stage_timings": {k: round(v, 2) for k, v in stage_timings.items()},
        }
        return (selected if sufficient else []), diagnostics


if __name__ == "__main__":
    retriever = OurRetriever()
    question = input("Enter a question: ")
    results = retriever.retrieve(question, top_k=5, candidate_k=15)
    print("\nRetrieved protocol sections:\n")
    for rank, result in enumerate(results, start=1):
        print(f"\n{rank}. {result['section_id']} - {result['title']}")
        print(f"RRF: {result['rrf_score']:.5f} | Sem: {result['semantic_score']:.5f} | BM25: {result['bm25_score']:.5f}")
        print(result["text"][:400])
