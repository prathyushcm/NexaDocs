import type { Metadata } from "next";
import { ForgotPasswordForm } from "@/components/AuthForms";
import { AuthShell } from "@/components/AuthShell";

export const metadata: Metadata = {
  title: "Reset Password — NexaDocs",
};

export default function ForgotPasswordPage() {
  return (
    <AuthShell
      title="Reset your password"
      subtitle="Enter your account email address to receive a secure password reset link."
    >
      <ForgotPasswordForm />
    </AuthShell>
  );
}
