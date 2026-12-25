/**
 * Server-only SMTP support email helper mirroring hardened Python `src/utils/email_service.py`.
 *
 * Security & privacy invariants:
 * - Never exposes `SUPPORT_EMAIL`, SMTP host, username, or password in UI/logs.
 * - Port 465 always uses implicit SSL/TLS regardless of `SMTP_USE_TLS`.
 * - Rejects placeholder emails and strips CRLF control chars from headers.
 * - Checks `info.rejected` so refused recipients never report fake success.
 */

import nodemailer from "nodemailer";
import { EMAIL_RE } from "../auth/validation.ts";

export const DELIVERY_FAILED_MESSAGE =
  "Your support ticket was saved, but email delivery failed. Please try again later.";

const PLACEHOLDER_EMAILS = new Set([
  "support@example.com",
  "admin@example.com",
  "you@example.com",
  "noreply@example.com",
  "user@example.com",
]);

function sanitizeHeader(value: string, maxLen = 200): string {
  return String(value ?? "").replace(/[\r\n\x00]+/g, " ").trim().slice(0, maxLen);
}

export function getServerSupportEmail(): string {
  const raw = (process.env.SUPPORT_EMAIL ?? "").trim();
  if (!raw) return "";
  if (raw.startsWith("[") && raw.endsWith("]")) return "";
  if (PLACEHOLDER_EMAILS.has(raw.toLowerCase())) return "";
  if (!EMAIL_RE.test(raw)) return "";
  return raw;
}

export function getServerSmtpConfig(): {
  host: string;
  port: number;
  username: string;
  password: string;
  fromEmail: string;
  useTls: boolean;
} | null {
  const host = (process.env.SMTP_HOST ?? "").trim();
  const username = (process.env.SMTP_USERNAME ?? "").trim();
  const password = (process.env.SMTP_PASSWORD ?? "").trim();
  const missing = [
    !host ? "SMTP_HOST" : null,
    !username ? "SMTP_USERNAME" : null,
    !password ? "SMTP_PASSWORD" : null,
  ].filter(Boolean) as string[];

  if (missing.length > 0) {
    if (missing.length < 3) {
      console.warn(`[nexadocs:email] SMTP partially configured; missing: ${missing.join(", ")}`);
    }
    return null;
  }

  let port = Number.parseInt((process.env.SMTP_PORT ?? "587").trim(), 10);
  if (!Number.isFinite(port) || port < 1 || port > 65535) {
    port = 587;
  }
  const rawFrom = sanitizeHeader(process.env.SMTP_FROM_EMAIL ?? "", 254);
  const fromEmail =
    rawFrom && EMAIL_RE.test(rawFrom) ? rawFrom : sanitizeHeader(username, 254);

  const rawTls = (process.env.SMTP_USE_TLS ?? "true").trim().toLowerCase();
  const useTls = !["0", "false", "no", "off"].includes(rawTls);

  return { host, port, username, password, fromEmail, useTls };
}

export function getSupportEmailAvailability(): {
  available: boolean;
} {
  return {
    available: Boolean(getServerSupportEmail() && getServerSmtpConfig()),
  };
}

export async function sendSupportEmail(params: {
  ticketRef: string;
  senderEmail: string;
  subject: string;
  message: string;
}): Promise<{ delivered: boolean; status: "sent" | "unavailable" | "failed"; userMessage: string }> {
  const recipient = getServerSupportEmail();
  const smtp = getServerSmtpConfig();
  if (!recipient || !smtp) {
    return {
      delivered: false,
      status: "unavailable",
      userMessage:
        "Support email delivery is currently unavailable. Your request has been submitted and saved.",
    };
  }

  const safeRef = sanitizeHeader(params.ticketRef, 40);
  const safeSender = sanitizeHeader(params.senderEmail, 254);
  const safeSubject = sanitizeHeader(params.subject, 160);
  const body =
    `New NexaDocs Support Request\n` +
    `Reference: ${safeRef}\n` +
    `From: ${safeSender || "Not provided"}\n` +
    `Subject: ${safeSubject}\n\n` +
    `${params.message.trim()}\n`;

  try {
    const isImplicitSsl = smtp.port === 465;
    const transporter = nodemailer.createTransport({
      host: smtp.host,
      port: smtp.port,
      secure: isImplicitSsl,
      requireTLS: !isImplicitSsl && smtp.useTls,
      auth: { user: smtp.username, pass: smtp.password },
      connectionTimeout: 15_000,
      greetingTimeout: 15_000,
      socketTimeout: 15_000,
    });

    const info = await transporter.sendMail({
      from: smtp.fromEmail,
      to: recipient,
      replyTo: EMAIL_RE.test(safeSender) ? safeSender : undefined,
      subject: `[NexaDocs ${safeRef}] ${safeSubject}`,
      text: body,
    });

    if (Array.isArray(info.rejected) && info.rejected.length > 0) {
      console.warn(
        `[nexadocs:email] SMTP rejected recipients (rejected_count=${info.rejected.length})`,
      );
      return { delivered: false, status: "failed", userMessage: DELIVERY_FAILED_MESSAGE };
    }

    return {
      delivered: true,
      status: "sent",
      userMessage:
        "Your support request has been submitted successfully. Thank you for contacting NexaDocs.",
    };
  } catch (err) {
    const code = (err as { responseCode?: number; code?: string })?.responseCode ?? (err as { code?: string })?.code ?? "unknown";
    console.warn(
      `[nexadocs:email] Delivery failed: type=${err instanceof Error ? err.name : "Error"} code=${String(code)}`,
    );
    return { delivered: false, status: "failed", userMessage: DELIVERY_FAILED_MESSAGE };
  }
}
