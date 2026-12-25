import type { Metadata } from "next";
import { LoginForm } from "@/components/AuthForms";
import { AuthShell } from "@/components/AuthShell";
import { sanitizeRedirectPath } from "@/lib/auth/validation";

export const metadata: Metadata = {
  title: "Sign In — NexaDocs",
};

const ERROR_MESSAGES: Record<string, string> = {
  env_missing:
    "Supabase environment variables are not configured. Set NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY in .env.local or Vercel.",
  link_invalid:
    "This verification or password reset link is invalid or has expired. Please request a new email.",
};

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const rawNext = typeof params.next === "string" ? params.next : undefined;
  const nextPath = sanitizeRedirectPath(rawNext, "/dashboard");
  const confirmed = params.confirmed === "1";
  const reset = params.reset === "1";
  const errKey = typeof params.error === "string" ? params.error : "";

  const initialNotice = confirmed
    ? "Your email address has been confirmed! Please sign in to continue."
    : reset
      ? "Your password has been updated. Please sign in with your new password."
      : null;

  return (
    <AuthShell
      title="Welcome back"
      subtitle="Sign in to access your private document workspace."
    >
      <LoginForm
        nextPath={nextPath}
        initialNotice={initialNotice}
        initialError={ERROR_MESSAGES[errKey] ?? null}
      />
    </AuthShell>
  );
}
