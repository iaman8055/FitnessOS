import type { Metadata } from "next";

import { ReportCatalogView } from "@/features/reports/catalog-view";

export const metadata: Metadata = { title: "Reports · Platform" };

export default function Page() {
  return <ReportCatalogView scope="platform" />;
}
