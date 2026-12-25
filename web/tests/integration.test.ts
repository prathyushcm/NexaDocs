import assert from "node:assert/strict";
import test from "node:test";
import nodemailer from "nodemailer";
import {
  DELIVERY_FAILED_MESSAGE,
  sendSupportEmail,
} from "../src/lib/email/support-email.ts";
import {
  EmbeddingServiceError,
  formatPgVectorLiteral,
  RemoteFastApiEmbeddingProvider,
} from "../src/lib/embeddings/service-client.ts";
import { DEFAULT_EVALUATION_QUESTIONS } from "../src/lib/evaluation/dataset.ts";
import { scoreEvaluationQuestion } from "../src/lib/evaluation/evaluator.ts";
import { DocumentLoadError, loadDocumentBytes } from "../src/lib/ingestion/document-loader.ts";
import { cleanText } from "../src/lib/ingestion/text-cleaner.ts";
import { splitDocuments } from "../src/lib/ingestion/text-splitter.ts";
import {
  buildRagPrompt,
  deduplicateSources,
  type RetrievedChunkItem,
} from "../src/lib/llm/prompt-templates.ts";

function buildUnitVector(seed = 1): number[] {
  return Array.from({ length: 384 }, (_, idx) => (idx === seed % 384 ? 1 : 0.01));
}

/** Build a valid minimal 1-page PDF binary containing searchable ASCII text. */
function makeMinimalPdf(text: string): Uint8Array {
  const escaped = text.replace(/([()\\])/g, "\\$1");
  const contentStream = `BT /F1 12 Tf 72 720 Td (${escaped}) Tj ET`;
  const objects = [
    "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
    "2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
    "3 0 obj << /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /MediaBox [0 0 612 792] /Contents 5 0 R >> endobj\n",
    "4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    `5 0 obj << /Length ${contentStream.length} >> stream\n${contentStream}\nendstream endobj\n`,
  ];

  let body = "%PDF-1.4\n";
  const offsets: number[] = [0];
  for (const obj of objects) {
    offsets.push(Buffer.byteLength(body, "latin1"));
    body += obj;
  }
  const xrefPos = Buffer.byteLength(body, "latin1");
  body += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (let i = 1; i < offsets.length; i++) {
    body += `${String(offsets[i]).padStart(10, "0")} 00000 n \n`;
  }
  body += `trailer << /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefPos}\n%%EOF\n`;
  return new Uint8Array(Buffer.from(body, "latin1"));
}

test("RemoteFastApiEmbeddingProvider batches requests, sends Bearer auth, and normalizes 384-dim vectors", async () => {
  const prevUrl = process.env.EMBEDDING_SERVICE_URL;
  const prevSecret = process.env.EMBEDDING_SERVICE_SECRET;
  const origFetch = globalThis.fetch;
  const capturedCalls: { url: string; auth: string | null; count: number; inputType: string }[] = [];

  try {
    process.env.EMBEDDING_SERVICE_URL = "http://127.0.0.1:8000/";
    process.env.EMBEDDING_SERVICE_SECRET = "mock-bearer-secret";

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const parsed = JSON.parse(String(init?.body ?? "{}")) as {
        inputs: string[];
        input_type: string;
      };
      const headers = new Headers(init?.headers);
      capturedCalls.push({
        url: String(input),
        auth: headers.get("Authorization"),
        count: parsed.inputs.length,
        inputType: parsed.input_type,
      });
      return new Response(
        JSON.stringify({
          model: "all-MiniLM-L6-v2",
          dimension: 384,
          embeddings: parsed.inputs.map((_, idx) => buildUnitVector(idx)),
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    const provider = new RemoteFastApiEmbeddingProvider({ maxBatchSize: 2 });
    const docs = ["chunk A", "chunk B", "chunk C"];
    const docVecs = await provider.embedDocuments(docs);
    assert.equal(docVecs.length, 3);
    assert.equal(capturedCalls.length, 2);
    assert.equal(capturedCalls[0].url, "http://127.0.0.1:8000/embed");
    assert.equal(capturedCalls[0].auth, "Bearer mock-bearer-secret");
    assert.equal(capturedCalls[0].inputType, "document");
    assert.equal(capturedCalls[0].count, 2);
    assert.equal(capturedCalls[1].count, 1);

    for (const v of docVecs) {
      assert.equal(v.length, 384);
      const norm = Math.sqrt(v.reduce((s, x) => s + x * x, 0));
      assert.ok(Math.abs(norm - 1) < 1e-6);
    }

    const qVec = await provider.embedQuery("What is RAG?");
    assert.equal(qVec.length, 384);
    assert.equal(capturedCalls[2].inputType, "query");
    assert.ok(formatPgVectorLiteral(qVec).startsWith("["));
  } finally {
    globalThis.fetch = origFetch;
    if (prevUrl === undefined) delete process.env.EMBEDDING_SERVICE_URL;
    else process.env.EMBEDDING_SERVICE_URL = prevUrl;
    if (prevSecret === undefined) delete process.env.EMBEDDING_SERVICE_SECRET;
    else process.env.EMBEDDING_SERVICE_SECRET = prevSecret;
  }
});

test("RemoteFastApiEmbeddingProvider handles 401, 429, 500, dim mismatch, timeout, and missing config", async () => {
  const prevUrl = process.env.EMBEDDING_SERVICE_URL;
  const prevSecret = process.env.EMBEDDING_SERVICE_SECRET;
  const origFetch = globalThis.fetch;

  try {
    delete process.env.EMBEDDING_SERVICE_URL;
    delete process.env.EMBEDDING_SERVICE_SECRET;
    const provider = new RemoteFastApiEmbeddingProvider({ timeoutMs: 200 });
    await assert.rejects(() => provider.embedQuery("hi"), /not configured/i);
    await assert.rejects(() => provider.embedQuery("   "), /cannot be empty/i);

    process.env.EMBEDDING_SERVICE_URL = "http://127.0.0.1:8000";
    process.env.EMBEDDING_SERVICE_SECRET = "mock-bearer-secret";

    const scenarios: { status: number; body: unknown; expected: RegExp }[] = [
      { status: 401, body: {}, expected: /rejected server authentication/i },
      { status: 429, body: {}, expected: /rate limit/i },
      { status: 500, body: {}, expected: /HTTP 500/i },
      { status: 200, body: { dimension: 768, embeddings: [] }, expected: /dimension 768/i },
      { status: 200, body: { dimension: 384, embeddings: [] }, expected: /unexpected number/i },
    ];

    for (const sc of scenarios) {
      globalThis.fetch = (async () =>
        new Response(JSON.stringify(sc.body), {
          status: sc.status,
          headers: { "Content-Type": "application/json" },
        })) as typeof fetch;

      await assert.rejects(
        () => provider.embedQuery("test query"),
        (err: unknown) => err instanceof EmbeddingServiceError && sc.expected.test(err.message),
      );
    }

    globalThis.fetch = (async () => {
      const err = new Error("aborted");
      err.name = "AbortError";
      throw err;
    }) as typeof fetch;
    await assert.rejects(() => provider.embedQuery("slow query"), /timed out/i);
  } finally {
    globalThis.fetch = origFetch;
    if (prevUrl === undefined) delete process.env.EMBEDDING_SERVICE_URL;
    else process.env.EMBEDDING_SERVICE_URL = prevUrl;
    if (prevSecret === undefined) delete process.env.EMBEDDING_SERVICE_SECRET;
    else process.env.EMBEDDING_SERVICE_SECRET = prevSecret;
  }
});

test("sendSupportEmail enforces port 465 SSL, port 587 STARTTLS, rejected check, and unavailable state", async () => {
  const keys = [
    "SUPPORT_EMAIL",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "SMTP_FROM_EMAIL",
    "SMTP_USE_TLS",
  ] as const;
  const backup = new Map<string, string | undefined>();
  for (const k of keys) backup.set(k, process.env[k]);
  const origCreate = nodemailer.createTransport;
  const capturedOptions: { port?: number; secure?: boolean; requireTLS?: boolean }[] = [];

  try {
    for (const k of keys) delete process.env[k];
    const unavail = await sendSupportEmail({
      ticketRef: "NX-20261225-001",
      senderEmail: "user@example.org",
      subject: "Need help",
      message: "Cannot upload my document.",
    });
    assert.equal(unavail.status, "unavailable");
    assert.equal(unavail.delivered, false);

    process.env.SUPPORT_EMAIL = "ops@nexadocs-test.invalid";
    process.env.SMTP_HOST = "smtp.nexadocs-test.invalid";
    process.env.SMTP_USERNAME = "bot@nexadocs-test.invalid";
    process.env.SMTP_PASSWORD = "mock-smtp-secret-value";
    process.env.SMTP_PORT = "465";
    process.env.SMTP_USE_TLS = "false";

    (nodemailer as unknown as { createTransport: unknown }).createTransport = (
      opts: { port?: number; secure?: boolean; requireTLS?: boolean },
    ) => {
      capturedOptions.push(opts);
      return {
        sendMail: async (mail: { to: string; subject: string }) => {
          assert.equal(mail.to, "ops@nexadocs-test.invalid");
          assert.match(mail.subject, /NX-20261225-00[12]/);
          return { accepted: [mail.to], rejected: [] };
        },
      };
    };

    const ok465 = await sendSupportEmail({
      ticketRef: "NX-20261225-001",
      senderEmail: "user@example.org",
      subject: "Upload help\r\nInjected",
      message: "Please help me inspect my uploaded file.",
    });
    assert.equal(ok465.status, "sent");
    assert.equal(ok465.delivered, true);
    assert.equal(capturedOptions[0].secure, true);
    assert.equal(capturedOptions[0].requireTLS, false);
    assert.ok(!ok465.userMessage.includes("ops@nexadocs-test.invalid"));

    process.env.SMTP_PORT = "587";
    process.env.SMTP_USE_TLS = "true";
    const ok587 = await sendSupportEmail({
      ticketRef: "NX-20261225-002",
      senderEmail: "user@example.org",
      subject: "Port 587 check",
      message: "Verifying STARTTLS options on port 587.",
    });
    assert.equal(ok587.delivered, true);
    assert.equal(capturedOptions[1].secure, false);
    assert.equal(capturedOptions[1].requireTLS, true);

    // Refused recipients must report failed, never sent
    (nodemailer as unknown as { createTransport: unknown }).createTransport = () => ({
      sendMail: async () => ({ accepted: [], rejected: ["ops@nexadocs-test.invalid"] }),
    });
    const refused = await sendSupportEmail({
      ticketRef: "NX-20261225-003",
      senderEmail: "user@example.org",
      subject: "Refused test",
      message: "Testing refused recipient handling.",
    });
    assert.equal(refused.status, "failed");
    assert.equal(refused.userMessage, DELIVERY_FAILED_MESSAGE);

    // Thrown SMTP auth error must report failed without leaking credentials
    (nodemailer as unknown as { createTransport: unknown }).createTransport = () => ({
      sendMail: async () => {
        const err = new Error("Invalid login mock-smtp-secret-value") as Error & {
          responseCode?: number;
        };
        err.responseCode = 535;
        throw err;
      },
    });
    const authFail = await sendSupportEmail({
      ticketRef: "NX-20261225-004",
      senderEmail: "user@example.org",
      subject: "Auth fail test",
      message: "Testing SMTP authentication failure handling.",
    });
    assert.equal(authFail.status, "failed");
    assert.ok(!authFail.userMessage.includes("mock-smtp-secret-value"));
  } finally {
    (nodemailer as unknown as { createTransport: unknown }).createTransport = origCreate;
    for (const k of keys) {
      const v = backup.get(k);
      if (v === undefined) delete process.env[k];
      else process.env[k] = v;
    }
  }
});

test("PDF extraction and end-to-end ingestion -> prompt -> citation -> scoring pipeline", async () => {
  const samplePdf = makeMinimalPdf(
    "Supervised learning, unsupervised learning, and reinforcement learning are the three main types of machine learning.",
  );
  const segs = await loadDocumentBytes(samplePdf, "01_intro_to_machine_learning.pdf", "doc-int-1");
  assert.equal(segs.length, 1);
  assert.equal(segs[0].fileType, "pdf");
  assert.match(segs[0].text, /supervised learning/i);

  const chunks = splitDocuments(
    segs.map((s) => ({ ...s, text: cleanText(s.text) })),
    650,
    120,
  );
  assert.ok(chunks.length >= 1);

  const retrieved: RetrievedChunkItem[] = chunks.map((ch, idx) => ({
    rank: idx + 1,
    chunkId: `cid-${idx}`,
    chunkCode: ch.chunkCode,
    chunkIndex: ch.chunkIndex,
    documentId: "11111111-1111-4111-8111-111111111111",
    documentName: "01_intro_to_machine_learning.txt",
    fileType: "pdf",
    pageNumber: ch.pageNumber,
    sourceLocation: ch.sourceLocation,
    text: ch.content,
    score: 0.91,
  }));

  const prompt = buildRagPrompt(DEFAULT_EVALUATION_QUESTIONS[0].question, retrieved);
  assert.match(prompt, /<untrusted_document_context>/);
  const sources = deduplicateSources(retrieved);
  assert.equal(sources.length, 1);

  const scored = scoreEvaluationQuestion(DEFAULT_EVALUATION_QUESTIONS[0], {
    retrievedSources: sources.map((s) => s.document_name),
    topSimilarityScore: sources[0].best_score,
    combinedContext: retrieved.map((r) => r.text).join(" "),
    answer: "The three main types are supervised, unsupervised, and reinforcement learning.",
    llmAvailable: true,
  });
  assert.equal(scored.evaluation_result, "Pass");

  // Corrupted PDF fails cleanly with DocumentLoadError
  await assert.rejects(
    () => loadDocumentBytes(Buffer.from("%PDF-1.4\nbroken"), "broken.pdf", "doc-bad"),
    DocumentLoadError,
  );
});
