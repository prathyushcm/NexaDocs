import type { Metadata } from "next";
import { SignupForm } from "@/components/AuthForms";
import { AuthShell } from "@/components/AuthShell";

export const metadata: Metadata = {
  title: "Create Account — NexaDocs",
};

export default function SignupPage() {
  return (
    <AuthShell
      title="Create your workspace"
      subtitle="Set up your account to organize and query private documents."
    >
      <SignupForm />
    </AuthShell>
  );
}
