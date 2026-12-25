import type { Metadata } from "next";
import { EvaluationView } from "@/components/EvaluationView";
import { PageHeader } from "@/components/PageHeader";

export const metadata: Metadata = {
  title: "Evaluation — NexaDocs",
};

export default function EvaluationPage() {
  return (
    <div>
      <PageHeader
        icon="evaluation"
        title="Evaluation"
        description="Measure Retrieval Hit Rate, Keyword Coverage, Token F1, and Grounding Score across the 12-question benchmark suite."
      />
      <EvaluationView />
    </div>
  );
}
