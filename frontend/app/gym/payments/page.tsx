import type { Metadata } from "next";

import { PaymentsView } from "@/features/members/payments-view";

export const metadata: Metadata = { title: "Payments · Gym" };

export default function Page() {
  return <PaymentsView />;
}
