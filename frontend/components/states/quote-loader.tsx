"use client";

import { useIsFetching, useIsMutating } from "@tanstack/react-query";
import { Dumbbell } from "lucide-react";
import { useEffect, useState } from "react";

import { cn } from "@/lib/utils";

const QUOTES: { text: string; by?: string }[] = [
  { text: "The only bad workout is the one that didn't happen." },
  {
    text: "Discipline is choosing between what you want now and what you want most.",
    by: "Abraham Lincoln",
  },
  {
    text: "Strength doesn't come from what you can do. It comes from overcoming the things you once thought you couldn't.",
  },
  {
    text: "Success isn't always about greatness. It's about consistency.",
    by: "Dwayne Johnson",
  },
  {
    text: "Take care of your body. It's the only place you have to live.",
    by: "Jim Rohn",
  },
  {
    text: "Motivation gets you started. Habit keeps you going.",
    by: "Jim Ryun",
  },
  { text: "The pain you feel today will be the strength you feel tomorrow." },
  {
    text: "Small daily improvements are the key to staggering long-term results.",
  },
  { text: "You don't have to be extreme, just consistent." },
  { text: "It never gets easier. You just get stronger." },
  { text: "Train insane or remain the same." },
  { text: "A one-hour workout is 4% of your day. No excuses." },
  { text: "What seems impossible today will one day become your warm-up." },
  { text: "Sweat is just fat crying." },
  { text: "The body achieves what the mind believes." },
  { text: "Don't count the days. Make the days count.", by: "Muhammad Ali" },
  { text: "Great things never come from comfort zones." },
  { text: "Your only competition is who you were yesterday." },
  { text: "Fall in love with taking care of yourself." },
  { text: "Every rep counts. Every day counts." },
];

/** A random quote that changes every few seconds. Picked after mount (no hydration mismatch). */
function useRotatingQuote(intervalMs: number) {
  const [index, setIndex] = useState<number | null>(null);
  useEffect(() => {
    const next = () =>
      setIndex((prev) => {
        let i = Math.floor(Math.random() * QUOTES.length);
        if (i === prev) i = (i + 1) % QUOTES.length;
        return i;
      });
    const first = setTimeout(next, 0);
    const timer = setInterval(next, intervalMs);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [intervalMs]);
  return index === null ? null : QUOTES[index]!;
}

/** Full-area loading state: an animated bar and a fresh motivational quote each time. */
export function QuoteLoader({
  label = "Loading",
  className,
}: {
  label?: string;
  className?: string;
}) {
  const quote = useRotatingQuote(5000);
  return (
    <div
      role="status"
      aria-busy="true"
      aria-live="polite"
      className={cn(
        "flex min-h-64 flex-col items-center justify-center gap-5 rounded-lg border border-border bg-surface px-6 py-12 text-center",
        className,
      )}
    >
      <span className="flex size-12 animate-[quote-pulse_1.6s_ease-in-out_infinite] items-center justify-center rounded-full bg-lime text-obsidian">
        <Dumbbell aria-hidden className="size-6" />
      </span>
      <div className="w-full max-w-xs space-y-2">
        <div className="h-1.5 overflow-hidden rounded-full bg-border">
          <div className="h-full w-1/3 animate-[loading-bar_1.4s_ease-in-out_infinite] rounded-full bg-lime" />
        </div>
        <p className="text-xs font-medium uppercase tracking-wide text-text-muted">
          {label}…
        </p>
      </div>
      <figure className="min-h-16 max-w-md" aria-hidden={!quote}>
        {quote && (
          <div key={quote.text} className="animate-[quote-in_400ms_ease-out]">
            <blockquote className="text-base font-semibold leading-relaxed">
              “{quote.text}”
            </blockquote>
            {quote.by && (
              <figcaption className="mt-1 text-sm text-text-muted">
                — {quote.by}
              </figcaption>
            )}
          </div>
        )}
      </figure>
    </div>
  );
}

/** Thin bar at the top of the page while any request (search, save, refresh) is in flight. */
export function TopLoadingBar() {
  const busy = useIsFetching() + useIsMutating() > 0;
  return (
    <div
      aria-hidden
      className={cn(
        "pointer-events-none fixed inset-x-0 top-0 z-50 h-[3px] overflow-hidden transition-opacity duration-300",
        busy ? "opacity-100" : "opacity-0",
      )}
    >
      <div className="h-full w-1/3 animate-[loading-bar_1.2s_ease-in-out_infinite] bg-lime shadow-[0_0_8px_var(--lime)]" />
    </div>
  );
}
