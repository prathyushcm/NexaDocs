import type { Metadata } from "next";
import { PageHeader } from "@/components/PageHeader";
import { SettingsView } from "@/components/SettingsView";
import { requirePageUser } from "@/lib/auth/server";

export const metadata: Metadata = {
  title: "Settings — NexaDocs",
};

export const dynamic = "force-dynamic";

export default async function SettingsPage() {
  const { profile } = await requirePageUser("/settings");
  return (
    <div>
      <PageHeader
        icon="settings"
        title="Settings"
        description="Manage your profile, retrieval preferences, security settings, and account notices."
      />
      <SettingsView initialProfile={profile} />
    </div>
  );
}
