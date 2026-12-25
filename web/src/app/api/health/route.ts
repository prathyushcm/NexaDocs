import { NextResponse } from "next/server";
import { getSupportEmailAvailability } from "@/lib/email/support-email";
import { isEmbeddingServiceConfigured } from "@/lib/embeddings/service-client";
import { isGeminiConfigured } from "@/lib/llm/gemini";
import { isSupabaseEnvConfigured } from "@/lib/supabase/env";

/** Non-sensitive boolean-only service readiness check (zero secrets or URLs exposed). */
export async function GET() {
  return NextResponse.json({
    status: "ok",
    supabaseConfigured: isSupabaseEnvConfigured(),
    geminiConfigured: isGeminiConfigured(),
    embeddingServiceConfigured: isEmbeddingServiceConfigured(),
    supportEmailAvailable: getSupportEmailAvailability().available,
  });
}
