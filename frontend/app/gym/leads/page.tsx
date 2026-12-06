import type { Metadata } from "next";

import { PipelineView } from "@/features/leads/pipeline-view";

export const metadata: Metadata = { title: "Enquiries · Gym" };

export default function Page() {
  return <PipelineView />;
}
