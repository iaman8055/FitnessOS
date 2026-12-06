import type { Metadata } from "next";

import { WhatsAppSettingsView } from "@/features/whatsapp/settings-view";

export const metadata: Metadata = { title: "WhatsApp setup · Gym" };

export default function Page() {
  return <WhatsAppSettingsView />;
}
