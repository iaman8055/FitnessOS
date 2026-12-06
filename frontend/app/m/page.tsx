import type { Metadata } from "next";

import { MemberHome } from "@/features/member-app/member-home";

export const metadata: Metadata = { title: "Home" };

export default function Page() {
  return <MemberHome />;
}
