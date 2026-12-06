import type { Metadata } from "next";

import { ReportView } from "@/features/reports/report-view";

export const metadata: Metadata = { title: "Report · Gym" };

export default async function Page({ params }: { params: Promise<{ key: string }> }) {
  return <ReportView scope="gym" reportKey={(await params).key} />;
}
