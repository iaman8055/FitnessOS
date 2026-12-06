"use client";

import { ArrowRight, Building2, Dumbbell, Smartphone } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { Logo } from "@/components/layouts/logo";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/lib/auth/auth-provider";
import { homeFor } from "@/lib/auth/routing";

const POINTS = [
  { title: "For gym owners", body: "Members, memberships, staff and attendance in one place.", icon: Building2 },
  { title: "For trainers", body: "Assigned members, workout and nutrition plans.", icon: Dumbbell },
  { title: "For members", body: "Your plan, progress and gym updates on your phone.", icon: Smartphone },
];

/** Entry point: signed-in users go to their own surface; everyone else sees sign-in. */
export default function HomePage() {
  const { status, me } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (status === "authenticated" && me) router.replace(homeFor(me));
  }, [status, me, router]);

  return (
    <div className="min-h-dvh bg-obsidian text-cloud">
      <div className="mx-auto flex max-w-5xl flex-col gap-10 px-4 py-12 lg:py-20">
        <div className="flex items-center justify-between">
          <Logo />
          <Link href="/status" className="text-sm text-cloud/60 hover:text-cloud">
            System status
          </Link>
        </div>
        <div className="max-w-2xl space-y-5">
          <h1 className="font-display text-4xl font-extrabold leading-10 tracking-tight">
            Run the gym. <span className="text-lime">Coach the members.</span>
          </h1>
          <p className="text-base text-cloud/70">One account for owners, staff, trainers and members.</p>
          <Button asChild variant="accent" size="lg" disabled={status === "loading"}>
            <Link href="/login">
              {status === "loading" ? "Checking your session…" : "Sign in"} <ArrowRight aria-hidden />
            </Link>
          </Button>
        </div>
        <ul className="grid gap-3 sm:grid-cols-3">
          {POINTS.map(({ title, body, icon: Icon }) => (
            <li key={title} className="flex h-full items-start gap-4 rounded-lg border border-graphite-2 bg-graphite p-5">
              <Icon aria-hidden className="mt-0.5 size-5 text-lime" />
              <div className="space-y-1">
                <p className="font-semibold">{title}</p>
                <p className="text-sm text-cloud/65">{body}</p>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
