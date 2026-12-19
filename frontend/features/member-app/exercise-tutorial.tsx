"use client";

import { useQuery } from "@tanstack/react-query";
import { Info, Play, RotateCw, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { cn } from "@/lib/utils";

/** Opens the how-to sheet for an exercise (steps, muscles, tutorial video). */
export function useExerciseTutorial(exerciseId: string | null) {
  return useQuery({
    queryKey: ["me", "exercise-tutorial", exerciseId],
    enabled: Boolean(exerciseId),
    staleTime: 60 * 60 * 1000,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/me/workouts/exercises/{exercise_id}/tutorial", {
          params: { path: { exercise_id: exerciseId! } },
        }),
      ),
  });
}

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** Small round "how to" trigger used on exercise rows and cards. */
export function HowToButton({
  onClick,
  label,
  className,
}: {
  onClick: () => void;
  label: string;
  className?: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={`How to do ${label}`}
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 rounded-full border border-lime/40 bg-lime/10 px-3 py-1.5 text-xs font-semibold text-lime transition hover:bg-lime/20 active:scale-95",
        className,
      )}
    >
      <Play aria-hidden className="size-3.5 fill-current" /> How to
    </button>
  );
}

/** Bottom sheet with the exercise tutorial. ``exerciseId`` null = closed. */
export function ExerciseTutorialSheet({
  exerciseId,
  onClose,
}: {
  exerciseId: string | null;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const open = Boolean(exerciseId);
  const { data, isPending, error, refetch, isFetching } =
    useExerciseTutorial(exerciseId);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
  }, [open]);

  const video = data?.video ?? null;

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => e.target === ref.current && onClose()}
      aria-label={data ? `How to do ${data.name}` : "Exercise tutorial"}
      className="dark fixed inset-x-0 bottom-0 top-auto m-0 mx-auto max-h-[92dvh] w-full max-w-md overflow-y-auto rounded-t-3xl border border-border bg-bg p-0 text-text shadow-2xl backdrop:bg-black/70 backdrop:backdrop-blur-sm open:animate-[sheet-up_220ms_ease-out]"
    >
      {open && (
        <div className="pb-[calc(1.5rem+env(safe-area-inset-bottom))]">
          <div className="sticky top-0 z-10 flex items-center gap-3 bg-bg/95 px-5 pb-3 pt-3 backdrop-blur">
            <span
              aria-hidden
              className="absolute left-1/2 top-2 h-1 w-10 -translate-x-1/2 rounded-full bg-border"
            />
            <div className="mt-3 min-w-0 flex-1">
              <p className="text-xs font-semibold uppercase tracking-widest text-lime">
                How to do it
              </p>
              <h2 className="truncate font-display text-xl font-extrabold">
                {data?.name ?? "Loading…"}
              </h2>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close"
              className="mt-3 flex size-9 items-center justify-center rounded-full bg-graphite text-text-muted hover:text-text"
            >
              <X className="size-5" />
            </button>
          </div>

          <div className="space-y-5 px-5">
            {isPending ? (
              <>
                <Skeleton className="aspect-video w-full rounded-2xl" />
                <Skeleton className="h-40 rounded-2xl" />
              </>
            ) : error || !data ? (
              <div className="space-y-3 rounded-2xl bg-graphite p-4 text-sm">
                <p className="text-text-muted">
                  {error instanceof ApiError
                    ? error.detail
                    : "Couldn't load this tutorial. Check your connection."}
                </p>
                <button
                  type="button"
                  onClick={() => void refetch()}
                  disabled={isFetching}
                  className="inline-flex items-center gap-2 rounded-full bg-graphite-2 px-4 py-2 font-semibold"
                >
                  <RotateCw
                    aria-hidden
                    className={cn("size-4", isFetching && "animate-spin")}
                  />{" "}
                  Try again
                </button>
              </div>
            ) : (
              <>
                <VideoBlock video={video} name={data.name} />

                <div className="flex flex-wrap gap-2">
                  <Chip strong>{cap(data.primary_muscle)}</Chip>
                  {data.secondary_muscles.map((m) => (
                    <Chip key={m}>{cap(m)}</Chip>
                  ))}
                  {data.equipment.map((e) => (
                    <Chip key={e} outline>
                      {cap(e)}
                    </Chip>
                  ))}
                  <Chip outline>{cap(data.difficulty)}</Chip>
                </div>

                {data.instructions.length > 0 ? (
                  <section
                    aria-labelledby="steps-heading"
                    className="space-y-3"
                  >
                    <h3
                      id="steps-heading"
                      className="font-display text-lg font-extrabold"
                    >
                      Step by step
                    </h3>
                    <ol className="relative space-y-3">
                      <span
                        aria-hidden
                        className="absolute bottom-4 left-[15px] top-4 w-px bg-border"
                      />
                      {data.instructions.map((step, i) => (
                        <li key={i} className="relative flex gap-3">
                          <span className="relative z-[1] flex size-8 shrink-0 items-center justify-center rounded-full bg-lime font-display text-sm font-extrabold text-obsidian">
                            {i + 1}
                          </span>
                          <p className="pt-1 text-sm leading-relaxed">{step}</p>
                        </li>
                      ))}
                    </ol>
                    {data.is_unilateral && (
                      <p className="text-xs text-text-muted">
                        Work one side at a time: do all reps, then switch.
                      </p>
                    )}
                  </section>
                ) : (
                  <p className="text-sm text-text-muted">
                    Your trainer hasn&apos;t added steps for this exercise yet.
                    Ask them to show you the movement.
                  </p>
                )}

                <p className="flex gap-2 rounded-2xl bg-graphite p-3 text-xs text-text-muted">
                  <Info
                    aria-hidden
                    className="mt-0.5 size-4 shrink-0 text-lime"
                  />
                  Start light and focus on form. Stop if anything hurts and ask
                  your trainer; their notes on your plan come first.
                </p>
              </>
            )}
          </div>
        </div>
      )}
    </dialog>
  );
}

type Tutorial = NonNullable<ReturnType<typeof useExerciseTutorial>["data"]>;

/** Thumbnail first, player only after a tap (saves data; no YouTube cookies until play). */
function VideoBlock({
  video,
  name,
}: {
  video: Tutorial["video"];
  name: string;
}) {
  const [playing, setPlaying] = useState(false);
  const data = { name };
  return (
    <>
      {video?.embed_url ? (
        <div className="overflow-hidden rounded-2xl bg-black ring-1 ring-border">
          <div className="relative aspect-video w-full">
            {playing ? (
              <iframe
                src={`${video.embed_url}&autoplay=1&playsinline=1`}
                title={video.title ?? `${data.name} tutorial`}
                allow="accelerometer; autoplay; encrypted-media; gyroscope; picture-in-picture"
                allowFullScreen
                referrerPolicy="strict-origin-when-cross-origin"
                className="absolute inset-0 size-full"
              />
            ) : (
              <button
                type="button"
                onClick={() => setPlaying(true)}
                className="group absolute inset-0 size-full"
                aria-label={`Play ${data.name} tutorial video`}
              >
                {video.thumbnail_url && (
                  // eslint-disable-next-line @next/next/no-img-element -- external YouTube thumbnail
                  <img
                    src={video.thumbnail_url}
                    alt=""
                    className="absolute inset-0 size-full object-cover opacity-80 transition group-hover:opacity-100"
                  />
                )}
                <span className="absolute inset-0 bg-gradient-to-t from-black/70 via-transparent to-transparent" />
                <span className="absolute left-1/2 top-1/2 flex size-16 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full bg-lime text-obsidian shadow-lg shadow-lime/30 transition group-active:scale-95">
                  <Play aria-hidden className="ml-1 size-7 fill-current" />
                </span>
              </button>
            )}
          </div>
          {(video.title || video.channel) && (
            <div className="flex items-center gap-2 px-3 py-2.5 text-xs">
              <YouTubeMark />
              <span className="min-w-0 flex-1 truncate text-text-muted">
                {video.title}
                {video.channel && (
                  <span className="text-text"> · {video.channel}</span>
                )}
              </span>
            </div>
          )}
        </div>
      ) : video?.provider === "link" ? (
        // The gym linked a non-YouTube video; it can't play in-app, so it opens in the browser.
        <a
          href={video.watch_url}
          target="_blank"
          rel="noopener noreferrer"
          className="flex items-center justify-center gap-2 rounded-2xl bg-graphite p-4 text-sm font-semibold ring-1 ring-border"
        >
          <Play aria-hidden className="size-4 fill-current text-lime" /> Watch
          your gym&apos;s video
        </a>
      ) : null}
    </>
  );
}

function Chip({
  children,
  strong,
  outline,
}: {
  children: React.ReactNode;
  strong?: boolean;
  outline?: boolean;
}) {
  return (
    <span
      className={cn(
        "rounded-full px-3 py-1 text-xs font-semibold",
        strong
          ? "bg-lime text-obsidian"
          : outline
            ? "border border-border text-text-muted"
            : "bg-graphite-2 text-text",
      )}
    >
      {children}
    </span>
  );
}

/** The red play-button mark, to show a link or video comes from YouTube. */
function YouTubeMark() {
  return (
    <svg aria-hidden viewBox="0 0 24 17" className="h-3.5 w-5 shrink-0">
      <rect width="24" height="17" rx="4" fill="#ff0033" />
      <path d="M9.5 4.5v8l7-4z" fill="#fff" />
    </svg>
  );
}
