"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import {
  classifyAuthError,
  PRIVACY_POLICY_VERSION,
  sanitizeRedirectPath,
  validateEmailAddress,
  validateFullName,
  validatePasswordStrength,
} from "@/lib/auth/validation";
import { createSupabaseBrowserClient } from "@/lib/supabase/client";
import { isSupabaseEnvConfigured } from "@/lib/supabase/env";
import { Icon } from "./Icons";

const INPUT_CLASS =
  "h-11 w-full rounded-xl border border-border-strong bg-surface-input px-3.5 text-sm text-foreground placeholder:text-subtle transition-colors focus:border-gold focus:outline-none";

function PasswordInput({
  id,
  label,
  value,
  onChange,
  placeholder,
  autoComplete,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  autoComplete: string;
}) {
  const [visible, setVisible] = useState(false);

  return (
    <div>
      <label
        htmlFor={id}
        className="mb-1.5 block text-xs font-semibold tracking-wide text-muted"
      >
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          type={visible ? "text" : "password"}
          autoComplete={autoComplete}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          className={`${INPUT_CLASS} pr-11`}
        />
        <button
          type="button"
          onClick={() => setVisible((prev) => !prev)}
          aria-label={visible ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
          className="absolute inset-y-0 right-0 flex w-11 items-center justify-center text-muted transition-colors hover:text-gold"
        >
          <Icon name={visible ? "eyeOff" : "eye"} size={16} />
        </button>
      </div>
    </div>
  );
}

function NoticeBanner({
  tone,
  text,
}: {
  tone: "error" | "success" | "info";
  text: string;
}) {
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={`flex items-start gap-2.5 rounded-xl border border-l-4 border-l-gold px-3.5 py-2.5 text-xs leading-relaxed ${
        tone === "error"
          ? "border-gold/60 bg-gold-soft text-foreground"
          : tone === "success"
            ? "border-border-strong bg-surface-elevated text-foreground"
            : "border-border-strong bg-surface-elevated text-muted"
      }`}
    >
      <Icon
        name={tone === "error" ? "alert" : tone === "success" ? "check" : "info"}
        size={15}
        className="mt-0.5 shrink-0 text-gold"
      />
      <span>
        {tone === "error" ? <strong className="font-semibold">Error: </strong> : null}
        {text}
      </span>
    </div>
  );
}

function getCallbackUrl(nextPath?: string): string {
  const origin =
    typeof window !== "undefined"
      ? window.location.origin
      : (process.env.NEXT_PUBLIC_APP_URL ?? "").replace(/\/+$/, "");
  const base = `${origin}/auth/callback`;
  if (nextPath) {
    return `${base}?next=${encodeURIComponent(sanitizeRedirectPath(nextPath))}`;
  }
  return base;
}

export function LoginForm({
  nextPath = "/dashboard",
  initialNotice,
  initialError,
}: {
  nextPath?: string;
  initialNotice?: string | null;
  initialError?: string | null;
}) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(initialError ?? null);
  const [notice, setNotice] = useState<string | null>(initialNotice ?? null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setNotice(null);

    const em = validateEmailAddress(email);
    if (!em.ok) {
      setError(em.error ?? "Please enter a valid email address.");
      return;
    }
    if (!password) {
      setError("Please enter your password.");
      return;
    }
    if (!isSupabaseEnvConfigured()) {
      setError(
        "Supabase environment variables are not configured yet. Add NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY to .env.local.",
      );
      return;
    }

    setError(null);
    setLoading(true);
    try {
      const supabase = createSupabaseBrowserClient();
      const { error: authError } = await supabase.auth.signInWithPassword({
        email: em.value,
        password,
      });
      if (authError) {
        setError(classifyAuthError(authError.message));
        return;
      }
      const target = sanitizeRedirectPath(nextPath, "/dashboard");
      router.push(target);
      router.refresh();
    } catch {
      setError("Could not reach Supabase right now. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-4">
      {error ? <NoticeBanner tone="error" text={error} /> : null}
      {notice ? <NoticeBanner tone="success" text={notice} /> : null}

      <div>
        <label
          htmlFor="login-email"
          className="mb-1.5 block text-xs font-semibold tracking-wide text-muted"
        >
          Email address
        </label>
        <input
          id="login-email"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="you@example.com"
          className={INPUT_CLASS}
        />
      </div>

      <PasswordInput
        id="login-password"
        label="Password"
        value={password}
        onChange={setPassword}
        placeholder="Enter your password"
        autoComplete="current-password"
      />

      <div className="flex items-center justify-end">
        <Link
          href="/forgot-password"
          className="text-xs font-medium text-gold hover:underline"
        >
          Forgot password?
        </Link>
      </div>

      <button
        type="submit"
        disabled={loading}
        className="nexa-btn-primary inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-70"
      >
        {loading ? "Signing in…" : "Sign In"}
      </button>

      <div className="border-t border-border-subtle pt-4 text-center text-xs text-muted">
        Don&apos;t have an account?{" "}
        <Link href="/signup" className="font-semibold text-gold hover:underline">
          Create one
        </Link>
      </div>
    </form>
  );
}

export function SignupForm() {
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [acceptedPrivacy, setAcceptedPrivacy] = useState(false);
  const [acceptedTerms, setAcceptedTerms] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setNotice(null);

    const nm = validateFullName(fullName);
    if (!nm.ok) {
      setError(nm.error ?? "Please enter your full name.");
      return;
    }
    const em = validateEmailAddress(email);
    if (!em.ok) {
      setError(em.error ?? "Please enter a valid email address.");
      return;
    }
    const pw = validatePasswordStrength(password);
    if (!pw.ok) {
      setError(pw.error ?? "Password does not meet requirements.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    if (!acceptedPrivacy || !acceptedTerms) {
      setError("Please accept the Privacy Policy and Terms of Service to continue.");
      return;
    }
    if (!isSupabaseEnvConfigured()) {
      setError(
        "Supabase environment variables are not configured yet. Add NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY to .env.local.",
      );
      return;
    }

    setError(null);
    setLoading(true);
    try {
      const supabase = createSupabaseBrowserClient();
      const { data, error: authError } = await supabase.auth.signUp({
        email: em.value,
        password,
        options: {
          emailRedirectTo: getCallbackUrl("/dashboard"),
          data: {
            full_name: nm.value,
            accepted_privacy_version: PRIVACY_POLICY_VERSION,
            policy_accepted_at: new Date().toISOString(),
            accepted_terms: true,
          },
        },
      });
      if (authError) {
        setError(classifyAuthError(authError.message));
        return;
      }
      if (data.user && Array.isArray(data.user.identities) && data.user.identities.length === 0) {
        setError("An account with this email address already exists.");
        return;
      }
      if (data.session) {
        router.push("/dashboard");
        router.refresh();
        return;
      }
      setNotice(
        "Account created! Please check your email inbox and confirm your address before signing in.",
      );
      setPassword("");
      setConfirmPassword("");
    } catch {
      setError("Could not reach Supabase right now. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-4">
      {error ? <NoticeBanner tone="error" text={error} /> : null}
      {notice ? <NoticeBanner tone="success" text={notice} /> : null}

      <div>
        <label
          htmlFor="signup-name"
          className="mb-1.5 block text-xs font-semibold tracking-wide text-muted"
        >
          Full name
        </label>
        <input
          id="signup-name"
          type="text"
          autoComplete="name"
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
          placeholder="Your full name"
          className={INPUT_CLASS}
        />
      </div>

      <div>
        <label
          htmlFor="signup-email"
          className="mb-1.5 block text-xs font-semibold tracking-wide text-muted"
        >
          Email address
        </label>
        <input
          id="signup-email"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="you@example.com"
          className={INPUT_CLASS}
        />
      </div>

      <PasswordInput
        id="signup-password"
        label="Password"
        value={password}
        onChange={setPassword}
        placeholder="8+ chars, upper, lower, number"
        autoComplete="new-password"
      />

      <PasswordInput
        id="signup-confirm"
        label="Confirm password"
        value={confirmPassword}
        onChange={setConfirmPassword}
        placeholder="Re-enter your password"
        autoComplete="new-password"
      />

      <div className="space-y-2 pt-1 text-xs text-muted">
        <label className="flex cursor-pointer items-start gap-2.5">
          <input
            type="checkbox"
            checked={acceptedPrivacy}
            onChange={(e) => setAcceptedPrivacy(e.target.checked)}
            className="mt-0.5 h-4 w-4 accent-[#c6a15b]"
          />
          <span>
            I acknowledge the{" "}
            <Link href="/privacy" className="font-medium text-gold hover:underline">
              Privacy Policy
            </Link>{" "}
            (v{PRIVACY_POLICY_VERSION}).
          </span>
        </label>
        <label className="flex cursor-pointer items-start gap-2.5">
          <input
            type="checkbox"
            checked={acceptedTerms}
            onChange={(e) => setAcceptedTerms(e.target.checked)}
            className="mt-0.5 h-4 w-4 accent-[#c6a15b]"
          />
          <span>
            I agree to the{" "}
            <Link href="/terms" className="font-medium text-gold hover:underline">
              Terms of Service
            </Link>
            .
          </span>
        </label>
      </div>

      <button
        type="submit"
        disabled={loading}
        className="nexa-btn-primary inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-70"
      >
        {loading ? "Creating account…" : "Create Account"}
      </button>

      <div className="border-t border-border-subtle pt-4 text-center text-xs text-muted">
        Already have an account?{" "}
        <Link href="/login" className="font-semibold text-gold hover:underline">
          Sign in
        </Link>
      </div>
    </form>
  );
}

export function ForgotPasswordForm() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setNotice(null);

    const em = validateEmailAddress(email);
    if (!em.ok) {
      setError(em.error ?? "Please enter a valid email address.");
      return;
    }
    if (!isSupabaseEnvConfigured()) {
      setError(
        "Supabase environment variables are not configured yet. Add NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY to .env.local.",
      );
      return;
    }

    setError(null);
    setLoading(true);
    try {
      const supabase = createSupabaseBrowserClient();
      const { error: authError } = await supabase.auth.resetPasswordForEmail(
        em.value,
        { redirectTo: getCallbackUrl("/reset-password") },
      );
      if (authError) {
        setError(classifyAuthError(authError.message));
        return;
      }
      // Non-enumerating confirmation message
      setNotice(
        "If an account exists for that email address, a password reset link has been sent.",
      );
    } catch {
      setError("Could not reach Supabase right now. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-4">
      {error ? <NoticeBanner tone="error" text={error} /> : null}
      {notice ? <NoticeBanner tone="success" text={notice} /> : null}

      <div>
        <label
          htmlFor="forgot-email"
          className="mb-1.5 block text-xs font-semibold tracking-wide text-muted"
        >
          Account email address
        </label>
        <input
          id="forgot-email"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="you@example.com"
          className={INPUT_CLASS}
        />
      </div>

      <button
        type="submit"
        disabled={loading}
        className="nexa-btn-primary inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-70"
      >
        {loading ? "Sending link…" : "Send Reset Link"}
      </button>

      <div className="border-t border-border-subtle pt-4 text-center text-xs text-muted">
        Remembered your password?{" "}
        <Link href="/login" className="font-semibold text-gold hover:underline">
          Back to Sign In
        </Link>
      </div>
    </form>
  );
}

export function ResetPasswordForm() {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setNotice(null);

    const pw = validatePasswordStrength(password);
    if (!pw.ok) {
      setError(pw.error ?? "Password does not meet requirements.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    if (!isSupabaseEnvConfigured()) {
      setError("Supabase environment variables are not configured.");
      return;
    }

    setError(null);
    setLoading(true);
    try {
      const supabase = createSupabaseBrowserClient();
      const { error: updateError } = await supabase.auth.updateUser({
        password,
      });
      if (updateError) {
        setError(classifyAuthError(updateError.message));
        return;
      }
      await supabase.auth.signOut();
      setNotice("Your password has been updated. Redirecting to Sign In…");
      router.push("/login?reset=1");
      router.refresh();
    } catch {
      setError("Could not update your password right now. Please request a new reset link.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-4">
      {error ? <NoticeBanner tone="error" text={error} /> : null}
      {notice ? <NoticeBanner tone="success" text={notice} /> : null}

      <PasswordInput
        id="reset-password"
        label="New password"
        value={password}
        onChange={setPassword}
        placeholder="8+ chars, upper, lower, number"
        autoComplete="new-password"
      />

      <PasswordInput
        id="reset-confirm"
        label="Confirm new password"
        value={confirmPassword}
        onChange={setConfirmPassword}
        placeholder="Re-enter your new password"
        autoComplete="new-password"
      />

      <button
        type="submit"
        disabled={loading}
        className="nexa-btn-primary inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-70"
      >
        {loading ? "Updating password…" : "Set New Password"}
      </button>

      <div className="border-t border-border-subtle pt-4 text-center text-xs text-muted">
        <Link href="/login" className="font-semibold text-gold hover:underline">
          Cancel and return to Sign In
        </Link>
      </div>
    </form>
  );
}
