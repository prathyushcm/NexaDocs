"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Icon } from "./Icons";

export function SupportForm({ defaultEmail = "" }: { defaultEmail?: string }) {
  const [email, setEmail] = useState(defaultEmail);
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [honeypot, setHoneypot] = useState("");
  const [emailAvailable, setEmailAvailable] = useState<boolean | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [flash, setFlash] = useState<{
    tone: "success" | "warning" | "error";
    text: string;
    ticketRef: string;
  } | null>(null);

  useEffect(() => {
    void fetch("/api/support", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d: { available?: boolean } | null) => {
        if (typeof d?.available === "boolean") setEmailAvailable(d.available);
      })
      .catch(() => {});
  }, []);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    setFlash(null);
    setSubmitting(true);

    try {
      const res = await fetch("/api/support", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: email.trim(),
          subject: subject.trim(),
          message: message.trim(),
          honeypot,
        }),
      });
      const data = (await res.json()) as {
        ticketRef?: string;
        emailStatus?: "sent" | "unavailable" | "failed";
        message?: string;
        error?: string;
      };
      if (!res.ok || !data.ticketRef) {
        setError(data.error ?? "Could not submit your support request.");
        return;
      }

      const tone =
        data.emailStatus === "sent"
          ? "success"
          : data.emailStatus === "unavailable"
            ? "warning"
            : "error";
      setFlash({
        tone,
        text: data.message ?? "Your support request has been submitted.",
        ticketRef: data.ticketRef,
      });
      setSubject("");
      setMessage("");
      setHoneypot("");
    } catch {
      setError("Network error while submitting your support request.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-4">
      {emailAvailable === false ? (
        <div className="flex items-start gap-2.5 rounded-xl border border-gold/40 bg-gold-soft px-4 py-3 text-xs text-foreground">
          <Icon name="info" size={15} className="mt-0.5 text-gold" />
          <span>
            Support email delivery is currently unavailable. Your request can
            still be submitted and saved.
          </span>
        </div>
      ) : null}

      {flash ? (
        <div
          role={flash.tone === "error" ? "alert" : "status"}
          className={`flex items-start gap-2.5 rounded-xl border border-l-4 border-l-gold px-4 py-3 text-xs text-foreground ${
            flash.tone === "success"
              ? "border-border-strong bg-surface-elevated"
              : "border-gold/60 bg-gold-soft"
          }`}
        >
          <Icon
            name={flash.tone === "success" ? "check" : "alert"}
            size={15}
            className="mt-0.5 shrink-0 text-gold"
          />
          <span>
            {flash.tone === "error" ? <strong className="font-semibold">Notice: </strong> : null}
            {flash.text} Reference: <code className="font-mono font-semibold">{flash.ticketRef}</code>
          </span>
        </div>
      ) : null}

      {error ? (
        <div role="alert" className="rounded-xl border border-gold/60 border-l-4 border-l-gold bg-gold-soft px-4 py-3 text-xs text-foreground">
          <strong className="font-semibold">Error:</strong> {error}
        </div>
      ) : null}

      <form onSubmit={handleSubmit} className="nexa-card space-y-4 rounded-2xl p-6">
        <div>
          <label htmlFor="sup-email" className="mb-1.5 block text-xs font-semibold text-muted">
            Your email address
          </label>
          <input
            id="sup-email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            className="h-11 w-full rounded-xl border border-border-strong bg-surface-input px-3.5 text-sm text-foreground focus:border-gold focus:outline-none"
          />
        </div>
        <div>
          <label htmlFor="sup-subj" className="mb-1.5 block text-xs font-semibold text-muted">
            Subject
          </label>
          <input
            id="sup-subj"
            type="text"
            required
            minLength={3}
            maxLength={160}
            value={subject}
            onChange={(e) => setSubject(e.target.value)}
            placeholder="Briefly describe your request (3–160 characters)"
            className="h-11 w-full rounded-xl border border-border-strong bg-surface-input px-3.5 text-sm text-foreground focus:border-gold focus:outline-none"
          />
        </div>
        <div>
          <label htmlFor="sup-msg" className="mb-1.5 block text-xs font-semibold text-muted">
            Message
          </label>
          <textarea
            id="sup-msg"
            rows={5}
            required
            minLength={10}
            maxLength={4000}
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder="Share details so we can help (10–4,000 characters)…"
            className="w-full rounded-xl border border-border-strong bg-surface-input px-3.5 py-2.5 text-sm text-foreground focus:border-gold focus:outline-none"
          />
        </div>
        {/* Invisible anti-bot honeypot */}
        <div className="sr-only" aria-hidden="true">
          <label htmlFor="sup-hp">Leave this field blank</label>
          <input
            id="sup-hp"
            type="text"
            tabIndex={-1}
            autoComplete="off"
            value={honeypot}
            onChange={(e) => setHoneypot(e.target.value)}
          />
        </div>

        <button
          type="submit"
          disabled={submitting}
          className="nexa-btn-primary inline-flex h-11 w-full items-center justify-center rounded-xl text-sm font-semibold disabled:opacity-60"
        >
          {submitting ? "Submitting…" : "Submit Support Request"}
        </button>
      </form>
    </div>
  );
}
