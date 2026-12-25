import type { Metadata } from "next";
import { InfoShell } from "@/components/InfoShell";
import { SupportForm } from "@/components/SupportForm";
import { getOptionalUser } from "@/lib/auth/server";

export const metadata: Metadata = { title: "Contact & Support — NexaDocs" };
export const dynamic = "force-dynamic";

export default async function ContactPage() {
  const { user } = await getOptionalUser();
  return (
    <InfoShell
      title="Contact & Support"
      subtitle="Submit a question or issue and receive a ticket reference."
    >
      <SupportForm defaultEmail={user?.email ?? ""} />
    </InfoShell>
  );
}
