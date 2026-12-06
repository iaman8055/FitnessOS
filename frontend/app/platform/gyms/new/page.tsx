import type { Metadata } from "next";

import { GymCreateForm } from "@/features/platform/gym-create-form";

export const metadata: Metadata = { title: "Register gym · Platform Admin" };

export default function Page() {
  return <GymCreateForm />;
}
