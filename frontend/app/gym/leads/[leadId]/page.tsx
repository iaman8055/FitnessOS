import type { Metadata } from "next";

import { LeadDetailView } from "@/features/leads/lead-detail";

export const metadata: Metadata = { title: "Enquiry · Gym" };

export default async function Page({ params }: { params: Promise<{ leadId: string }> }) {
  return <LeadDetailView id={(await params).leadId} />;
}
