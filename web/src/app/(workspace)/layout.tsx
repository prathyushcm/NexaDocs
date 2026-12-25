import type { ReactNode } from "react";
import { WorkspaceShell } from "@/components/WorkspaceShell";
import { requirePageUser } from "@/lib/auth/server";

export const dynamic = "force-dynamic";

export default async function WorkspaceLayout({
  children,
}: {
  children: ReactNode;
}) {
  const { profile } = await requirePageUser("/dashboard");
  return <WorkspaceShell user={profile}>{children}</WorkspaceShell>;
}
