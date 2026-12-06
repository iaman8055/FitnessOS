import type { Metadata } from "next";

import { ReportView } from "@/features/reports/report-view";

export const metadata: Metadata = { title: "Report · Platform" };

export default async function Page({ params }: { params: Promise<{ key: string }> }) {
  return <ReportView scope="platform" reportKey={(await params).key} />;
}
