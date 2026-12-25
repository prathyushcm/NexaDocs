"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import type { AuthenticatedUserSummary } from "@/lib/auth/server";
import { PRIVACY_POLICY_VERSION } from "@/lib/auth/validation";
import { Icon } from "./Icons";
import { CardSkeleton } from "./Skeleton";
import { StatusBadge } from "./StatusBadge";

type TabId = "profile" | "preferences" | "security" | "legal" | "deletion";
type PolicyType = "privacy_policy" | "terms_of_service";

interface PolicyAcceptanceRow {
  policy_type: PolicyType | string;
  policy_version: string;
  accepted_at: string;
}

const EFFECTIVE_DATE = "2026-12-23";

const TABS: { id: TabId; label: string }[] = [
  { id: "profile", label: "Profile" },
  { id: "preferences", label: "Preferences" },
  { id: "security", label: "Security" },
  { id: "legal", label: "Legal and Policies" },
  { id: "deletion", label: "Account Deletion" },
];

const POLICIES: {
  type: PolicyType;
  title: string;
  href: string;
  summary: string;
}[] = [
  {
    type: "privacy_policy",
    title: "Privacy Policy",
    href: "/privacy",
    summary:
      "Covers account metadata, private per-user Storage files, extracted chunks and 384-dim embeddings, chat history, evaluation runs, and server-side Google Gemini processing.",
  },
  {
    type: "terms_of_service",
    title: "Terms of Service",
    href: "/terms",
    summary:
      "Covers document ownership rights, acceptable use, multi-user isolation rules, API rate-limit respect, and verifying AI-generated answers against cited sources.",
  },
];

export function SettingsView({
  initialProfile,
}: {
  initialProfile: AuthenticatedUserSummary;
}) {
  const [tab, setTab] = useState<TabId>("profile");
  const [profile, setProfile] = useState(initialProfile);
  const [fullName, setFullName] = useState(initialProfile.fullName);
  const [topK, setTopK] = useState(initialProfile.prefTopK);
  const [minScore, setMinScore] = useState(initialProfile.prefMinScore);
  const [chunkSize, setChunkSize] = useState(initialProfile.prefChunkSize);
  const [chunkOverlap, setChunkOverlap] = useState(initialProfile.prefChunkOverlap);
  const [acceptances, setAcceptances] = useState<PolicyAcceptanceRow[]>([]);
  const [policiesLoading, setPoliciesLoading] = useState(true);
  const [policiesError, setPoliciesError] = useState<string | null>(null);
  const [consentChecked, setConsentChecked] = useState<Record<PolicyType, boolean>>({
    privacy_policy: false,
    terms_of_service: false,
  });
  const [acceptingType, setAcceptingType] = useState<PolicyType | null>(null);

  // Account Deletion danger-zone (non-executing UI only)
  const [deleteConfirmText, setDeleteConfirmText] = useState("");
  const [deleteAck, setDeleteAck] = useState(false);
  const [deleteNotice, setDeleteNotice] = useState<string | null>(null);

  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAcceptances = useCallback(async () => {
    setPoliciesLoading(true);
    setPoliciesError(null);
    try {
      const res = await fetch("/api/profile", { cache: "no-store" });
      if (!res.ok) {
        const d = (await res.json().catch(() => ({}))) as { error?: string };
        setPoliciesError(d.error ?? "Could not load policy acceptance status.");
        return;
      }
      const data = (await res.json()) as {
        policyAcceptances?: PolicyAcceptanceRow[];
      };
      setAcceptances(data.policyAcceptances ?? []);
    } catch {
      setPoliciesError("Network error while loading policy acceptance records.");
    } finally {
      setPoliciesLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void fetch("/api/profile", { cache: "no-store" })
      .then(async (r) => {
        if (cancelled) return;
        if (!r.ok) {
          const d = (await r.json().catch(() => ({}))) as { error?: string };
          setPoliciesError(d.error ?? "Could not load policy acceptance status.");
          return;
        }
        const data = (await r.json()) as {
          policyAcceptances?: PolicyAcceptanceRow[];
        };
        if (!cancelled) setAcceptances(data.policyAcceptances ?? []);
      })
      .catch(() => {
        if (!cancelled) {
          setPoliciesError("Network error while loading policy acceptance records.");
        }
      })
      .finally(() => {
        if (!cancelled) setPoliciesLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function findAcceptedRecord(type: PolicyType): PolicyAcceptanceRow | undefined {
    return acceptances.find(
      (a) =>
        a.policy_type === type && a.policy_version === PRIVACY_POLICY_VERSION,
    );
  }

  async function saveProfile(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setSaving(true);
    setNotice(null);
    setError(null);
    try {
      const res = await fetch("/api/profile", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: "profile", full_name: fullName.trim() }),
      });
      const data = (await res.json()) as {
        profile?: AuthenticatedUserSummary;
        error?: string;
      };
      if (!res.ok || !data.profile) throw new Error(data.error ?? "Update failed.");
      setProfile(data.profile);
      setNotice("Profile updated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save profile.");
    } finally {
      setSaving(false);
    }
  }

  async function savePreferences(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setSaving(true);
    setNotice(null);
    setError(null);
    try {
      const res = await fetch("/api/profile", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          kind: "preferences",
          pref_top_k: Number(topK),
          pref_min_score: Number(minScore),
          pref_chunk_size: Number(chunkSize),
          pref_chunk_overlap: Number(chunkOverlap),
        }),
      });
      const data = (await res.json()) as {
        profile?: AuthenticatedUserSummary;
        error?: string;
      };
      if (!res.ok || !data.profile) throw new Error(data.error ?? "Update failed.");
      setProfile(data.profile);
      setNotice("Preferences saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save preferences.");
    } finally {
      setSaving(false);
    }
  }

  async function handleAcceptPolicy(type: PolicyType) {
    if (!consentChecked[type]) {
      setError("Please check the explicit consent box before recording acceptance.");
      return;
    }
    setAcceptingType(type);
    setNotice(null);
    setError(null);
    try {
      const res = await fetch("/api/policies/accept", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          policy_type: type,
          policy_version: PRIVACY_POLICY_VERSION,
          confirmed: true,
        }),
      });
      const data = (await res.json()) as {
        alreadyAccepted?: boolean;
        error?: string;
      };
      if (!res.ok) throw new Error(data.error ?? "Could not record acceptance.");
      setNotice(
        data.alreadyAccepted
          ? `Version v${PRIVACY_POLICY_VERSION} was already accepted; original record preserved.`
          : `Acceptance recorded for v${PRIVACY_POLICY_VERSION}.`,
      );
      setConsentChecked((prev) => ({ ...prev, [type]: false }));
      await loadAcceptances();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not record acceptance.");
    } finally {
      setAcceptingType(null);
    }
  }

  function handleDeletionPreview(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setDeleteNotice(
      "Account deletion execution is disabled in Phase 2. No account, document, or database record was deleted. To request manual deletion, submit a ticket through the Contact & Support page.",
    );
  }

  return (
    <div className="space-y-6">
      <div
        role="tablist"
        aria-label="Settings sections"
        className="flex flex-wrap gap-2 border-b border-border-subtle pb-3"
      >
        {TABS.map((t) => {
          const active = tab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => {
                setTab(t.id);
                setNotice(null);
                setError(null);
                setDeleteNotice(null);
              }}
              className={`rounded-xl border px-4 py-2 text-xs font-semibold transition-colors ${
                active
                  ? "border-gold/50 bg-gold-soft text-gold"
                  : "border-border-subtle bg-surface text-muted hover:text-foreground"
              }`}
            >
              {t.label}
            </button>
          );
        })}
      </div>

      {error ? (
        <div
          role="alert"
          className="rounded-xl border border-gold/60 border-l-4 border-l-gold bg-gold-soft px-4 py-3 text-xs text-foreground"
        >
          <strong className="font-semibold">Error:</strong> {error}
        </div>
      ) : null}
      {notice ? (
        <div
          role="status"
          className="rounded-xl border border-border-strong border-l-4 border-l-gold bg-surface-elevated px-4 py-3 text-xs text-foreground"
        >
          {notice}
        </div>
      ) : null}

      {/* 1. Profile */}
      {tab === "profile" ? (
        <form onSubmit={saveProfile} className="nexa-card space-y-5 rounded-2xl p-6">
          <div className="flex flex-wrap items-center gap-4">
            <div className="inline-flex h-14 w-14 shrink-0 items-center justify-center rounded-full border border-gold/40 bg-gold-soft text-lg font-bold text-gold">
              {profile.initials}
            </div>
            <div>
              <h2 className="text-base font-semibold text-foreground">
                {profile.fullName}
              </h2>
              <p className="text-xs text-muted">{profile.email}</p>
              {profile.createdAt ? (
                <p className="mt-0.5 font-mono text-[11px] text-subtle">
                  Member since {profile.createdAt.slice(0, 10)}
                </p>
              ) : null}
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="prof-name"
                className="mb-1.5 block text-xs font-semibold text-muted"
              >
                Full name
              </label>
              <input
                id="prof-name"
                type="text"
                minLength={2}
                maxLength={100}
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="h-11 w-full rounded-xl border border-border-strong bg-surface-input px-3.5 text-sm text-foreground focus:border-gold focus:outline-none"
              />
            </div>
            <div>
              <label
                htmlFor="prof-email"
                className="mb-1.5 block text-xs font-semibold text-muted"
              >
                Email address (read-only)
              </label>
              <input
                id="prof-email"
                type="email"
                disabled
                value={profile.email}
                className="h-11 w-full cursor-not-allowed rounded-xl border border-border-subtle bg-surface-input px-3.5 text-sm text-subtle"
              />
            </div>
          </div>
          <button
            type="submit"
            disabled={saving}
            className="nexa-btn-primary inline-flex h-10 items-center rounded-xl px-5 text-xs font-semibold disabled:opacity-60"
          >
            {saving ? "Saving…" : "Save Profile"}
          </button>
        </form>
      ) : null}

      {/* 2. Preferences */}
      {tab === "preferences" ? (
        <form onSubmit={savePreferences} className="nexa-card space-y-5 rounded-2xl p-6">
          <div>
            <h2 className="text-base font-semibold text-foreground">
              Retrieval &amp; Chunking Preferences
            </h2>
            <p className="mt-1 text-xs text-muted">
              Default settings applied when querying and indexing documents in your workspace.
            </p>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="pref-topk"
                className="mb-1.5 block text-xs font-semibold text-muted"
              >
                Retrieval Top-K (1–12)
              </label>
              <input
                id="pref-topk"
                type="number"
                min={1}
                max={12}
                value={topK}
                onChange={(e) => setTopK(Number(e.target.value))}
                className="h-11 w-full rounded-xl border border-border-strong bg-surface-input px-3.5 text-sm text-foreground focus:border-gold focus:outline-none"
              />
            </div>
            <div>
              <label
                htmlFor="pref-min"
                className="mb-1.5 block text-xs font-semibold text-muted"
              >
                Minimum Similarity Score (0.0–1.0)
              </label>
              <input
                id="pref-min"
                type="number"
                min={0}
                max={1}
                step={0.05}
                value={minScore}
                onChange={(e) => setMinScore(Number(e.target.value))}
                className="h-11 w-full rounded-xl border border-border-strong bg-surface-input px-3.5 text-sm text-foreground focus:border-gold focus:outline-none"
              />
            </div>
            <div>
              <label
                htmlFor="pref-cs"
                className="mb-1.5 block text-xs font-semibold text-muted"
              >
                Chunk Size (200–2000 chars)
              </label>
              <input
                id="pref-cs"
                type="number"
                min={200}
                max={2000}
                step={50}
                value={chunkSize}
                onChange={(e) => setChunkSize(Number(e.target.value))}
                className="h-11 w-full rounded-xl border border-border-strong bg-surface-input px-3.5 text-sm text-foreground focus:border-gold focus:outline-none"
              />
            </div>
            <div>
              <label
                htmlFor="pref-co"
                className="mb-1.5 block text-xs font-semibold text-muted"
              >
                Chunk Overlap (chars)
              </label>
              <input
                id="pref-co"
                type="number"
                min={0}
                max={1950}
                step={10}
                value={chunkOverlap}
                onChange={(e) => setChunkOverlap(Number(e.target.value))}
                className="h-11 w-full rounded-xl border border-border-strong bg-surface-input px-3.5 text-sm text-foreground focus:border-gold focus:outline-none"
              />
            </div>
          </div>

          <div className="rounded-xl border border-border-subtle bg-surface-elevated p-3.5 text-xs text-subtle">
            Embedding model is fixed to{" "}
            <code className="font-mono text-foreground">all-MiniLM-L6-v2</code> (384
            dimensions) to match the live pgvector schema. Switch Dark/Light theme
            using the toggle in the top-right header.
          </div>

          <button
            type="submit"
            disabled={saving}
            className="nexa-btn-primary inline-flex h-10 items-center rounded-xl px-5 text-xs font-semibold disabled:opacity-60"
          >
            {saving ? "Saving…" : "Save Preferences"}
          </button>
        </form>
      ) : null}

      {/* 3. Security */}
      {tab === "security" ? (
        <section className="nexa-card space-y-4 rounded-2xl p-6">
          <div>
            <h2 className="text-base font-semibold text-foreground">
              Security &amp; Access Controls
            </h2>
            <p className="mt-1 text-xs text-muted">
              Active protections enforcing isolation for your workspace.
            </p>
          </div>
          <div className="space-y-3 text-sm text-muted">
            <div className="flex items-start gap-3 rounded-xl border border-border-subtle bg-surface-elevated p-4">
              <Icon name="shield" size={18} className="mt-0.5 shrink-0 text-gold" />
              <div>
                <div className="font-semibold text-foreground">
                  HTTP-Only Cookie Sessions &amp; Row Level Security
                </div>
                <p className="mt-1 text-xs leading-relaxed">
                  Every protected page and API route verifies your session server-side
                  via <code className="font-mono">supabase.auth.getUser()</code> and
                  enforces PostgreSQL Row Level Security using your own JWT.
                </p>
              </div>
            </div>
            <div className="flex items-start gap-3 rounded-xl border border-border-subtle bg-surface-elevated p-4">
              <Icon name="lock" size={18} className="mt-0.5 shrink-0 text-gold" />
              <div>
                <div className="font-semibold text-foreground">
                  Password Management
                </div>
                <p className="mt-1 text-xs leading-relaxed">
                  Need to rotate your password? Request a single-use recovery link from{" "}
                  <Link href="/forgot-password" className="font-medium text-gold hover:underline">
                    Reset Password
                  </Link>
                  .
                </p>
              </div>
            </div>
          </div>
        </section>
      ) : null}

      {/* 4. Legal and Policies */}
      {tab === "legal" ? (
        <section className="space-y-4">
          {policiesError ? (
            <div
              role="alert"
              className="rounded-xl border border-gold/60 border-l-4 border-l-gold bg-gold-soft px-4 py-3 text-xs text-foreground"
            >
              <strong className="font-semibold">Error:</strong> {policiesError}
            </div>
          ) : null}

          {policiesLoading ? (
            <CardSkeleton rows={4} />
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              {POLICIES.map((pol) => {
                const record = findAcceptedRecord(pol.type);
                const accepted = Boolean(record);
                return (
                  <article
                    key={pol.type}
                    className="nexa-card flex flex-col justify-between gap-4 rounded-2xl p-6"
                  >
                    <div className="space-y-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <h2 className="text-base font-semibold text-foreground">
                          {pol.title}
                        </h2>
                        <StatusBadge
                          label={
                            accepted
                              ? `Accepted v${PRIVACY_POLICY_VERSION}`
                              : `Pending v${PRIVACY_POLICY_VERSION}`
                          }
                          tone={accepted ? "gold" : "warning"}
                        />
                      </div>
                      <div className="font-mono text-[11px] text-subtle">
                        Active Version: v{PRIVACY_POLICY_VERSION} · Effective{" "}
                        {EFFECTIVE_DATE}
                      </div>
                      <p className="text-xs leading-relaxed text-muted">
                        {pol.summary}
                      </p>
                      <Link
                        href={pol.href}
                        className="inline-block text-xs font-semibold text-gold hover:underline"
                      >
                        Read full {pol.title} →
                      </Link>
                    </div>

                    {accepted && record ? (
                      <div className="rounded-xl border border-border-subtle bg-surface-elevated px-3.5 py-2.5 text-xs text-muted">
                        <div className="flex items-center gap-1.5 font-semibold text-foreground">
                          <Icon name="check" size={14} className="text-gold" />
                          Already accepted (no re-acceptance required)
                        </div>
                        <div className="mt-1 font-mono text-[11px] text-subtle">
                          Recorded at {record.accepted_at.slice(0, 19).replace("T", " ")} UTC
                        </div>
                      </div>
                    ) : (
                      <div className="space-y-3 border-t border-border-subtle pt-3">
                        <label className="flex cursor-pointer items-start gap-2.5 text-xs text-muted">
                          <input
                            type="checkbox"
                            checked={consentChecked[pol.type]}
                            onChange={(e) =>
                              setConsentChecked((prev) => ({
                                ...prev,
                                [pol.type]: e.target.checked,
                              }))
                            }
                            className="mt-0.5 h-4 w-4 accent-[#c6a15b]"
                          />
                          <span>
                            I have read and explicitly accept the {pol.title} (v
                            {PRIVACY_POLICY_VERSION}).
                          </span>
                        </label>
                        <button
                          type="button"
                          disabled={
                            !consentChecked[pol.type] || acceptingType === pol.type
                          }
                          onClick={() => void handleAcceptPolicy(pol.type)}
                          className="nexa-btn-primary inline-flex h-9 items-center rounded-lg px-4 text-xs font-semibold disabled:cursor-not-allowed disabled:opacity-60"
                        >
                          {acceptingType === pol.type
                            ? "Recording…"
                            : `Accept ${pol.title}`}
                        </button>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}

          {acceptances.length > 0 ? (
            <div className="nexa-card overflow-x-auto rounded-2xl p-5">
              <div className="mb-3 text-xs font-semibold uppercase tracking-wider text-muted">
                Preserved Acceptance History ({acceptances.length})
              </div>
              <table className="w-full min-w-[440px] border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-border-subtle text-subtle">
                    <th className="py-2 pr-3">Policy</th>
                    <th className="py-2 pr-3">Version</th>
                    <th className="py-2">Accepted Timestamp (UTC)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-subtle">
                  {acceptances.map((a, idx) => (
                    <tr key={`${a.policy_type}-${a.policy_version}-${idx}`}>
                      <td className="py-2 pr-3 font-medium text-foreground">
                        {a.policy_type === "privacy_policy"
                          ? "Privacy Policy"
                          : a.policy_type === "terms_of_service"
                            ? "Terms of Service"
                            : a.policy_type}
                      </td>
                      <td className="py-2 pr-3 font-mono text-muted">
                        v{a.policy_version}
                      </td>
                      <td className="py-2 font-mono text-subtle">
                        {a.accepted_at.slice(0, 19).replace("T", " ")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </section>
      ) : null}

      {/* 5. Account Deletion (Danger Zone — Non-Executing UI Only) */}
      {tab === "deletion" ? (
        <section className="nexa-card space-y-5 rounded-2xl border border-gold/60 border-l-4 border-l-gold p-6">
          <div className="flex flex-wrap items-center justify-between gap-2.5">
            <div>
              <h2 className="text-base font-semibold text-foreground">
                Danger Zone — Account Deletion
              </h2>
              <p className="mt-1 text-xs text-muted">
                Permanent account removal process (execution disabled in this phase).
              </p>
            </div>
            <StatusBadge label="Preview Only — Not Executed" tone="warning" />
          </div>

          <div className="rounded-xl border border-border-subtle bg-surface-elevated p-4 text-xs leading-relaxed text-muted">
            <div className="mb-2 font-semibold text-foreground">
              What full account deletion would permanently remove:
            </div>
            <ul className="list-disc space-y-1 pl-4">
              <li>Uploaded PDF/TXT files in private Storage (<code className="font-mono">nexadocs-files</code>).</li>
              <li>Document metadata, processing jobs, chunks, and 384-dim embeddings.</li>
              <li>Saved chat conversations, messages, and evaluation run history.</li>
              <li>Profile settings, policy acceptance records, and the Supabase Auth user record.</li>
            </ul>
            <p className="mt-3 text-foreground">
              Secure execution requires a privileged server-side endpoint holding{" "}
              <code className="font-mono">service_role</code> (never exposed in browser
              code). That endpoint is intentionally <strong>not implemented</strong> in
              Phase 2.
            </p>
          </div>

          <form onSubmit={handleDeletionPreview} className="space-y-4 border-t border-border-subtle pt-4">
            <label className="flex cursor-pointer items-start gap-2.5 text-xs text-muted">
              <input
                type="checkbox"
                checked={deleteAck}
                onChange={(e) => setDeleteAck(e.target.checked)}
                className="mt-0.5 h-4 w-4 accent-[#c6a15b]"
              />
              <span>
                I understand this is a confirmation interface only and no account or
                data will be deleted in Phase 2.
              </span>
            </label>
            <div className="max-w-xs">
              <label
                htmlFor="del-confirm-input"
                className="mb-1.5 block text-xs font-semibold text-muted"
              >
                Type <code className="font-mono text-gold">DELETE</code> to preview confirmation
              </label>
              <input
                id="del-confirm-input"
                type="text"
                value={deleteConfirmText}
                onChange={(e) => setDeleteConfirmText(e.target.value)}
                placeholder="DELETE"
                className="h-10 w-full rounded-xl border border-border-strong bg-surface-input px-3 font-mono text-sm text-foreground focus:border-gold focus:outline-none"
              />
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="submit"
                disabled={!deleteAck || deleteConfirmText.trim() !== "DELETE"}
                className="nexa-btn-secondary inline-flex h-10 items-center rounded-xl border-gold/60 px-4 text-xs font-semibold text-gold disabled:cursor-not-allowed disabled:opacity-50"
              >
                Verify Deletion Notice (No Data Deleted)
              </button>
              <Link
                href="/contact"
                className="text-xs font-semibold text-gold hover:underline"
              >
                Request via Contact &amp; Support →
              </Link>
            </div>
          </form>

          {deleteNotice ? (
            <div
              role="status"
              className="rounded-xl border border-gold/50 bg-gold-soft px-4 py-3 text-xs leading-relaxed text-foreground"
            >
              {deleteNotice}
            </div>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}
