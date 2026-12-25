import type { Metadata } from "next";

import { InvoicePage } from "@/features/billing/invoice-document";

export const metadata: Metadata = { title: "Invoice · Gym" };

export default async function Page({
  params,
}: {
  params: Promise<{ invoiceId: string }>;
}) {
  return <InvoicePage scope="gym" invoiceId={(await params).invoiceId} />;
}
