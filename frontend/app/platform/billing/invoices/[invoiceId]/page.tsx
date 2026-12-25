import type { Metadata } from "next";

import { InvoicePage } from "@/features/billing/invoice-document";

export const metadata: Metadata = { title: "Invoice · Platform Admin" };

export default async function Page({
  params,
}: {
  params: Promise<{ invoiceId: string }>;
}) {
  return <InvoicePage scope="platform" invoiceId={(await params).invoiceId} />;
}
