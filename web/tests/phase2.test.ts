import assert from "node:assert/strict";
import test from "node:test";
import { isEmbeddingServiceConfigured } from "../src/lib/embeddings/service-client.ts";
import { DEFAULT_EVALUATION_QUESTIONS } from "../src/lib/evaluation/dataset.ts";
import {
  computeClassificationMetrics,
  isRefusalAnswer,
  scoreEvaluationQuestion,
  summarizeEvaluation,
} from "../src/lib/evaluation/evaluator.ts";
import { isGeminiConfigured } from "../src/lib/llm/gemini.ts";
import { buildRagPrompt, SYSTEM_PROMPT } from "../src/lib/llm/prompt-templates.ts";

test("classification metrics and confusion matrix compute exact P/R/F1/Accuracy", () => {
  const m = computeClassificationMetrics({ tp: 3, fp: 1, fn: 1, tn: 1 });
  assert.equal(m.precision, 0.75);
  assert.equal(m.recall, 0.75);
  assert.equal(m.f1_score, 0.75);
  assert.equal(m.accuracy, 0.667);

  // Zero-division returns null honestly (never NaN or fake 0/100%)
  const zero = computeClassificationMetrics({ tp: 0, fp: 0, fn: 0, tn: 0 });
  assert.equal(zero.precision, null);
  assert.equal(zero.recall, null);
  assert.equal(zero.f1_score, null);
  assert.equal(zero.accuracy, null);

  const onlyNeg = computeClassificationMetrics({ tp: 0, fp: 0, fn: 0, tn: 2 });
  assert.equal(onlyNeg.precision, null);
  assert.equal(onlyNeg.recall, null);
  assert.equal(onlyNeg.f1_score, null);
  assert.equal(onlyNeg.accuracy, 1);
});

test("summarizeEvaluation derives TP/FP/FN/TN across grounded and negative items", () => {
  assert.equal(isRefusalAnswer("I could not find this information."), true);
  assert.equal(isRefusalAnswer("The codename is Cedar Compass."), false);

  const tpItem = scoreEvaluationQuestion(DEFAULT_EVALUATION_QUESTIONS[0], {
    retrievedSources: ["01_intro_to_machine_learning.txt"],
    topSimilarityScore: 0.88,
    combinedContext: "supervised learning unsupervised learning reinforcement learning",
    answer: "The three types are supervised, unsupervised, and reinforcement learning.",
    llmAvailable: true,
    hasGroundTruth: true,
  });
  const fnItem = scoreEvaluationQuestion(DEFAULT_EVALUATION_QUESTIONS[1], {
    retrievedSources: ["01_intro_to_machine_learning.txt"],
    topSimilarityScore: 0.35,
    combinedContext: "overfitting underfitting",
    answer: "I could not find this information in the provided documents.",
    llmAvailable: true,
    hasGroundTruth: true,
  });
  const tnItem = scoreEvaluationQuestion(DEFAULT_EVALUATION_QUESTIONS[11], {
    retrievedSources: [],
    topSimilarityScore: 0.12,
    combinedContext: "",
    answer: "The information is not available in the provided documents.",
    llmAvailable: true,
    hasGroundTruth: true,
  });
  const fpItem = scoreEvaluationQuestion(DEFAULT_EVALUATION_QUESTIONS[11], {
    retrievedSources: ["01_intro_to_machine_learning.txt"],
    topSimilarityScore: 0.25,
    combinedContext: "some text",
    answer: "The capital of Mars is Olympus City.",
    llmAvailable: true,
    hasGroundTruth: true,
  });

  assert.equal(tpItem.confusion_bucket, "TP");
  assert.equal(fnItem.confusion_bucket, "FN");
  assert.equal(tnItem.confusion_bucket, "TN");
  assert.equal(fpItem.confusion_bucket, "FP");

  const summ = summarizeEvaluation([tpItem, fnItem, tnItem, fpItem], {
    mode: "custom_ground_truth",
    documentId: "11111111-1111-4111-8111-111111111111",
    documentName: "two_page_doc.pdf",
    datasetLabel: "Custom Ground-Truth (4 Qs)",
  });
  assert.deepEqual(summ.confusion_matrix, { tp: 1, fp: 1, fn: 1, tn: 1 });
  assert.equal(summ.precision, 0.5);
  assert.equal(summ.recall, 0.5);
  assert.equal(summ.f1_score, 0.5);
  assert.equal(summ.accuracy, 0.5);
  assert.equal(summ.document_name, "two_page_doc.pdf");
});

test("retrieval_check mode never fabricates P/R/F1/Accuracy or confusion matrix", () => {
  const probe = scoreEvaluationQuestion(
    {
      question_id: "C01",
      question: "What is the main topic?",
      expected_answer: "",
      expected_source: "existing_two_page.pdf",
      key_terms: [],
      category: "factual",
    },
    {
      retrievedSources: ["existing_two_page.pdf"],
      topSimilarityScore: 0.79,
      combinedContext: "Sample two-page document excerpt.",
      answer: "",
      llmAvailable: false,
      hasGroundTruth: false,
    },
  );
  assert.equal(probe.evaluation_result, "Retrieval Only");
  assert.equal(probe.confusion_bucket, null);
  assert.equal(probe.keyword_coverage, null);
  assert.equal(probe.token_f1, null);
  assert.equal(probe.grounding_score, null);

  const summ = summarizeEvaluation([probe], {
    mode: "retrieval_check",
    documentName: "existing_two_page.pdf",
  });
  assert.equal(summ.precision, null);
  assert.equal(summ.recall, null);
  assert.equal(summ.f1_score, null);
  assert.equal(summ.accuracy, null);
  assert.equal(summ.confusion_matrix, null);
  assert.equal(summ.retrieval_hit_rate, 1);
  assert.equal(summ.llm_evaluated, 0);
});

test("placeholder env strings are honestly reported as unconfigured", () => {
  const prevGem = process.env.GEMINI_API_KEY;
  const prevUrl = process.env.EMBEDDING_SERVICE_URL;
  const prevSec = process.env.EMBEDDING_SERVICE_SECRET;
  try {
    process.env.GEMINI_API_KEY = "YOUR_GEMINI_API_KEY";
    assert.equal(isGeminiConfigured(), false);
    process.env.GEMINI_API_KEY = "real-like-non-placeholder-mock";
    assert.equal(isGeminiConfigured(), true);

    process.env.EMBEDDING_SERVICE_URL = "http://127.0.0.1:8000";
    process.env.EMBEDDING_SERVICE_SECRET = "YOUR_RANDOM_32_BYTE_SHARED_SECRET";
    assert.equal(isEmbeddingServiceConfigured(), false);
    process.env.EMBEDDING_SERVICE_SECRET = "real-like-random-secret-mock";
    assert.equal(isEmbeddingServiceConfigured(), true);
  } finally {
    if (prevGem === undefined) delete process.env.GEMINI_API_KEY;
    else process.env.GEMINI_API_KEY = prevGem;
    if (prevUrl === undefined) delete process.env.EMBEDDING_SERVICE_URL;
    else process.env.EMBEDDING_SERVICE_URL = prevUrl;
    if (prevSec === undefined) delete process.env.EMBEDDING_SERVICE_SECRET;
    else process.env.EMBEDDING_SERVICE_SECRET = prevSec;
  }
});

test("RAG prompt includes bounded conversation_history as untrusted passive data", () => {
  assert.match(SYSTEM_PROMPT, /<conversation_history>/);
  const history = Array.from({ length: 8 }, (_, i) => ({
    role: (i % 2 === 0 ? "user" : "assistant") as "user" | "assistant",
    content: `turn-${i}`,
  }));
  const prompt = buildRagPrompt(
    "What did it say about that?",
    [
      {
        rank: 1,
        chunkId: "c1",
        chunkCode: "d_p1_c1",
        chunkIndex: 0,
        documentId: "11111111-1111-4111-8111-111111111111",
        documentName: "two_page.pdf",
        fileType: "pdf",
        pageNumber: 1,
        sourceLocation: "two_page.pdf | Page 1",
        text: "Cedar Compass is the codename.",
        score: 0.9,
      },
    ],
    history,
  );
  assert.match(prompt, /<conversation_history>/);
  assert.match(prompt, /<\/conversation_history>/);
  // Only last 6 turns kept (turn-0 and turn-1 trimmed)
  assert.ok(!prompt.includes("turn-0"));
  assert.ok(prompt.includes("turn-7"));
  assert.match(prompt, /<untrusted_document_context>/);
});
