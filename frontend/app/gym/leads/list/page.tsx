import type { Metadata } from "next";

import type { LeadStatus } from "@/features/leads/api";
import { LeadsListView } from "@/features/leads/pipeline-view";

export const metadata: Metadata = { title: "All enquiries · Gym" };

const STATUSES = new Set(["new", "contacted", "visit_scheduled", "interested", "follow_up", "converted", "lost"]);

export default async function Page({ searchParams }: { searchParams: Promise<{ status?: string }> }) {
  const { status } = await searchParams;
  return <LeadsListView initialStatus={status && STATUSES.has(status) ? (status as LeadStatus) : undefined} />;
}
