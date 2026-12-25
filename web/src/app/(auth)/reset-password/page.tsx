import type { Metadata } from "next";
import Link from "next/link";
import { ResetPasswordForm } from "@/components/AuthForms";
import { AuthShell } from "@/components/AuthShell";
import { getOptionalUser } from "@/lib/auth/server";

export const metadata: Metadata = {
  title: "Set New Password — NexaDocs",
};

export default async function ResetPasswordPage() {
  const { user } = await getOptionalUser();

  return (
    <AuthShell
      title="Set a new password"
      subtitle="Choose a strong password for your NexaDocs account."
    >
      {user ? (
        <ResetPasswordForm />
      ) : (
        <div className="space-y-4 text-center text-sm text-muted">
          <p>
            No active password recovery session was found. Your reset link may
            have expired or already been used.
          </p>
          <Link
            href="/forgot-password"
            className="nexa-btn-primary inline-flex h-10 items-center justify-center rounded-xl px-5 text-xs font-semibold"
          >
            Request New Reset Link
          </Link>
        </div>
      )}
    </AuthShell>
  );
}
