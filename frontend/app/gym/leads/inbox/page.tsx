import type { Metadata } from "next";

import { InboxView } from "@/features/whatsapp/inbox-view";

export const metadata: Metadata = { title: "WhatsApp inbox · Gym" };

export default function Page() {
  return <InboxView />;
}
