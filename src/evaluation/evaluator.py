"""Transparent RAG evaluator measuring retrieval quality, answer quality, and grounding."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from config.settings import settings
from src.evaluation.test_dataset import DEFAULT_EVALUATION_QUESTIONS, EvaluationQuestion
from src.rag.rag_pipeline import RAGPipeline
from src.utils.file_utils import utc_now_iso

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
    "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "was", "were",
    "with", "what", "why", "how", "when", "where", "which", "who", "does", "do",
    "can", "will", "not", "their", "they", "them", "its", "into", "than", "then",
}


def _tokenize_content(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [w for w in words if len(w) > 2 and w not in _STOPWORDS]


def _token_f1(prediction: str, reference: str) -> float:
    pred_tokens = _tokenize_content(prediction)
    ref_tokens = _tokenize_content(reference)
    if not pred_tokens or not ref_tokens:
        return 0.0
    pred_set = set(pred_tokens)
    ref_set = set(ref_tokens)
    overlap = len(pred_set & ref_set)
    if overlap == 0:
        return 0.0
    precision = overlap / len(pred_set)
    recall = overlap / len(ref_set)
    return 2 * precision * recall / (precision + recall)


def _keyword_coverage(text: str, key_terms: list[str]) -> float:
    if not key_terms:
        return 1.0
    lower_text = (text or "").lower()
    hits = sum(1 for term in key_terms if term.lower() in lower_text)
    return hits / len(key_terms)


def _grounding_overlap(answer: str, context_text: str) -> float:
    """Measure fraction of answer content tokens present in retrieved context."""
    ans_tokens = set(_tokenize_content(answer))
    ctx_tokens = set(_tokenize_content(context_text))
    if not ans_tokens or not ctx_tokens:
        return 0.0
    return len(ans_tokens & ctx_tokens) / len(ans_tokens)


@dataclass
class QuestionEvalResult:
    """Evaluation output for a single benchmark question."""

    question_id: str
    category: str
    question: str
    expected_answer: str
    actual_answer: str
    expected_source: str
    retrieved_sources: list[str]
    top_similarity_score: float
    retrieval_hit: bool | None
    keyword_coverage: float | None
    token_f1: float | None
    grounding_score: float | None
    llm_available: bool
    evaluation_result: str  # "Pass" | "Partial" | "Fail" | "Retrieval Only"
    notes: str = ""


class RAGEvaluator:
    """Runs the benchmark dataset through RAGPipeline and records transparent metrics."""

    def __init__(
        self,
        pipeline: RAGPipeline,
        results_path: Path = settings.evaluation_results_file,
    ) -> None:
        self.pipeline = pipeline
        self.results_path = Path(results_path)
        self.results_path.parent.mkdir(parents=True, exist_ok=True)

    def evaluate_all(
        self,
        questions: list[EvaluationQuestion] | None = None,
        top_k: int | None = None,
        save_results: bool = True,
    ) -> dict[str, Any]:
        """Run evaluation across all questions and compute aggregate summary metrics."""
        dataset = questions if questions is not None else DEFAULT_EVALUATION_QUESTIONS
        results: list[QuestionEvalResult] = []

        for item in dataset:
            rag_res = self.pipeline.ask(item.question, top_k=top_k)
            retrieved_sources = [c.document_name for c in rag_res.retrieved_chunks]
            top_score = (
                round(rag_res.retrieved_chunks[0].score, 4)
                if rag_res.retrieved_chunks
                else 0.0
            )
            combined_context = " ".join(c.text for c in rag_res.retrieved_chunks)

            # 1. Retrieval hit check (not applicable for negative/out-of-scope questions)
            if item.category == "negative" or not item.expected_source:
                retrieval_hit: bool | None = None
            else:
                retrieval_hit = any(
                    item.expected_source.lower() in src.lower()
                    for src in retrieved_sources
                )

            llm_ok = rag_res.llm_error is None

            if not llm_ok:
                # Transparently report retrieval-only metrics when Ollama is offline
                eval_label = "Retrieval Only"
                note = "Ollama was unavailable; evaluated retrieval only."
                kw_cov = None
                f1 = None
                grounding = None
            else:
                kw_cov = round(_keyword_coverage(rag_res.answer, item.key_terms), 3)
                f1 = round(_token_f1(rag_res.answer, item.expected_answer), 3)
                grounding = round(_grounding_overlap(rag_res.answer, combined_context), 3)

                if item.category == "negative":
                    refused = any(
                        phrase in rag_res.answer.lower()
                        for phrase in (
                            "not available",
                            "could not find",
                            "not found",
                            "not mentioned",
                            "does not contain",
                            "cannot be found",
                            "no information",
                        )
                    )
                    eval_label = "Pass" if refused else "Fail"
                    note = (
                        "Correctly refused unsupported question."
                        if refused
                        else "Did not clearly state the answer is absent from documents."
                    )
                else:
                    if retrieval_hit and (kw_cov >= 0.5 or f1 >= 0.35) and grounding >= 0.35:
                        eval_label = "Pass"
                        note = "Expected source retrieved and answer grounded with key concepts."
                    elif retrieval_hit or kw_cov >= 0.33 or f1 >= 0.25:
                        eval_label = "Partial"
                        note = "Partially retrieved or covered some expected concepts."
                    else:
                        eval_label = "Fail"
                        note = "Missed expected source or key answer concepts."

            results.append(
                QuestionEvalResult(
                    question_id=item.question_id,
                    category=item.category,
                    question=item.question,
                    expected_answer=item.expected_answer,
                    actual_answer=rag_res.answer,
                    expected_source=item.expected_source or "(none — out of scope)",
                    retrieved_sources=retrieved_sources,
                    top_similarity_score=top_score,
                    retrieval_hit=retrieval_hit,
                    keyword_coverage=kw_cov,
                    token_f1=f1,
                    grounding_score=grounding,
                    llm_available=llm_ok,
                    evaluation_result=eval_label,
                    notes=note,
                )
            )

        summary = self._summarize(results)
        report = {
            "timestamp": utc_now_iso(),
            "embedding_model": self.pipeline.config.embedding_model_name,
            "ollama_model": self.pipeline.config.ollama_model,
            "top_k": top_k if top_k is not None else self.pipeline.config.top_k,
            "summary": summary,
            "results": [asdict(r) for r in results],
        }

        if save_results:
            with self.results_path.open("w", encoding="utf-8") as f:
                json.dump(report, f, indent=2, ensure_ascii=False)

        return report

    def _summarize(self, results: list[QuestionEvalResult]) -> dict[str, Any]:
        total = len(results)
        retrieval_items = [r for r in results if r.retrieval_hit is not None]
        retrieval_hits = sum(1 for r in retrieval_items if r.retrieval_hit)

        llm_items = [r for r in results if r.llm_available]
        avg_kw = (
            round(sum(r.keyword_coverage or 0.0 for r in llm_items) / len(llm_items), 3)
            if llm_items
            else None
        )
        avg_f1 = (
            round(sum(r.token_f1 or 0.0 for r in llm_items) / len(llm_items), 3)
            if llm_items
            else None
        )
        avg_grounding = (
            round(sum(r.grounding_score or 0.0 for r in llm_items) / len(llm_items), 3)
            if llm_items
            else None
        )

        counts = {"Pass": 0, "Partial": 0, "Fail": 0, "Retrieval Only": 0}
        for r in results:
            counts[r.evaluation_result] = counts.get(r.evaluation_result, 0) + 1

        return {
            "total_questions": total,
            "retrieval_evaluated": len(retrieval_items),
            "retrieval_hits": retrieval_hits,
            "retrieval_hit_rate": (
                round(retrieval_hits / len(retrieval_items), 3) if retrieval_items else 0.0
            ),
            "llm_evaluated": len(llm_items),
            "avg_keyword_coverage": avg_kw,
            "avg_token_f1": avg_f1,
            "avg_grounding_score": avg_grounding,
            "status_counts": counts,
        }

    def load_latest_results(self) -> dict[str, Any] | None:
        """Load the most recently saved evaluation report, if any."""
        if not self.results_path.exists():
            return None
        try:
            with self.results_path.open("r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return None
