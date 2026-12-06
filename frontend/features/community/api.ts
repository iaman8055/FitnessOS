"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, unwrapEmpty } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type Post = S["PostOut"];
export type Comment = S["CommentOut"];
export type Notice = S["NoticeOut"];
export type GymEvent = S["GymEventOut"];
export type Registration = S["RegistrationOut"];
export type Competition = S["CompetitionOut"];
export type Leaderboard = S["LeaderboardOut"];
export type Participant = S["ParticipantOut"];
export type Score = S["ScoreOut"];
export type Achievement = S["AchievementOut"];
export type WallEntry = S["WallEntry"];
export type Report = S["ReportOut"];
export type Birthday = S["BirthdayOut"];
export type Reaction = S["ReactionBody"]["reaction"];

/** Staff screens call /gym/*, the member app calls /me/*. */
export type Scope = "gym" | "me";

const KEY = ["community"] as const;
const invalidate = (qc: ReturnType<typeof useQueryClient>) => void qc.invalidateQueries({ queryKey: KEY });

export const communityError = (e: unknown) =>
  e instanceof ApiError ? (e.isFeatureLocked ? "Community isn't included in this gym's plan." : e.detail) : "Something went wrong. Try again.";

export const REACTIONS: { key: NonNullable<Reaction>; emoji: string; label: string }[] = [
  { key: "like", emoji: "👍", label: "Like" },
  { key: "clap", emoji: "👏", label: "Applause" },
  { key: "fire", emoji: "🔥", label: "Fire" },
  { key: "strong", emoji: "💪", label: "Strong" },
];

// --- feed ----------------------------------------------------------------------------------

export function useFeed(scope: Scope, includeHidden = false) {
  return useInfiniteQuery({
    queryKey: [...KEY, scope, "feed", includeHidden],
    initialPageParam: undefined as string | undefined,
    retry: false,
    queryFn: async ({ pageParam }) =>
      scope === "gym"
        ? unwrap(await api.GET("/api/v1/gym/community/feed", { params: { query: { before: pageParam, include_hidden: includeHidden } } }))
        : unwrap(await api.GET("/api/v1/me/community/feed", { params: { query: { before: pageParam } } })),
    getNextPageParam: (last) => last.next_before ?? undefined,
  });
}

export function useCreatePost() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["PostCreate"]) => unwrap(await api.POST("/api/v1/gym/community/posts", { body })),
    onSuccess: () => invalidate(qc),
  });
}

export function useUpdatePost() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: S["PostUpdate"] }) =>
      unwrap(await api.PATCH("/api/v1/gym/community/posts/{post_id}", { params: { path: { post_id: id } }, body })),
    onSuccess: () => invalidate(qc),
  });
}

export function useHidePost() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, reason }: { id: string; reason: string | null }) =>
      reason === null
        ? unwrap(await api.POST("/api/v1/gym/community/posts/{post_id}/restore", { params: { path: { post_id: id } } }))
        : unwrap(await api.POST("/api/v1/gym/community/posts/{post_id}/hide", { params: { path: { post_id: id } }, body: { reason } })),
    onSuccess: () => invalidate(qc),
  });
}

export function useReact(scope: Scope) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, reaction }: { id: string; reaction: Reaction }) =>
      scope === "gym"
        ? unwrap(await api.PUT("/api/v1/gym/community/posts/{post_id}/reaction", { params: { path: { post_id: id } }, body: { reaction } }))
        : unwrap(await api.PUT("/api/v1/me/community/posts/{post_id}/reaction", { params: { path: { post_id: id } }, body: { reaction } })),
    onSuccess: () => invalidate(qc),
  });
}

export function useComments(scope: Scope, postId: string | null) {
  return useQuery({
    queryKey: [...KEY, scope, "comments", postId],
    enabled: Boolean(postId),
    queryFn: async () =>
      scope === "gym"
        ? unwrap(await api.GET("/api/v1/gym/community/posts/{post_id}/comments", { params: { path: { post_id: postId! } } }))
        : unwrap(await api.GET("/api/v1/me/community/posts/{post_id}/comments", { params: { path: { post_id: postId! } } })),
  });
}

export function useAddComment(scope: Scope) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ postId, body }: { postId: string; body: string }) =>
      scope === "gym"
        ? unwrap(await api.POST("/api/v1/gym/community/posts/{post_id}/comments", { params: { path: { post_id: postId } }, body: { body } }))
        : unwrap(await api.POST("/api/v1/me/community/posts/{post_id}/comments", { params: { path: { post_id: postId } }, body: { body } })),
    onSuccess: () => invalidate(qc),
  });
}

export function useRemoveComment(scope: Scope) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      scope === "gym"
        ? unwrapEmpty(await api.DELETE("/api/v1/gym/community/comments/{comment_id}", { params: { path: { comment_id: id } } }))
        : unwrapEmpty(await api.DELETE("/api/v1/me/community/comments/{comment_id}", { params: { path: { comment_id: id } } })),
    onSuccess: () => invalidate(qc),
  });
}

export function useReport() {
  return useMutation({
    mutationFn: async (body: S["ReportCreate"]) => unwrapEmpty(await api.POST("/api/v1/me/community/reports", { body })),
  });
}

export function useReports() {
  return useQuery({ queryKey: [...KEY, "reports"], retry: false, queryFn: async () => unwrap(await api.GET("/api/v1/gym/community/reports")) });
}

export function useResolveReport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["ResolveReport"]) => unwrapEmpty(await api.POST("/api/v1/gym/community/reports/resolve", { body })),
    onSuccess: () => invalidate(qc),
  });
}

export function useBirthdays(days = 7, enabled = true) {
  return useQuery({
    queryKey: [...KEY, "birthdays", days],
    enabled,
    retry: false,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/community/birthdays", { params: { query: { days } } })),
  });
}

// --- notices -------------------------------------------------------------------------------

export function useNotices(scope: Scope) {
  return useQuery({
    queryKey: [...KEY, scope, "notices"],
    retry: false,
    queryFn: async () => (scope === "gym" ? unwrap(await api.GET("/api/v1/gym/notices")) : unwrap(await api.GET("/api/v1/me/notices"))),
  });
}

export function useSaveNotice() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: S["NoticeCreate"] | S["NoticeUpdate"] }) =>
      id
        ? unwrap(await api.PATCH("/api/v1/gym/notices/{notice_id}", { params: { path: { notice_id: id } }, body: body as S["NoticeUpdate"] }))
        : unwrap(await api.POST("/api/v1/gym/notices", { body: body as S["NoticeCreate"] })),
    onSuccess: () => invalidate(qc),
  });
}

export function useReadNotice(scope: Scope) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      scope === "gym"
        ? unwrapEmpty(await api.POST("/api/v1/gym/notices/{notice_id}/read", { params: { path: { notice_id: id } } }))
        : unwrapEmpty(await api.POST("/api/v1/me/notices/{notice_id}/read", { params: { path: { notice_id: id } } })),
    onSuccess: () => invalidate(qc),
  });
}

// --- events --------------------------------------------------------------------------------

export function useEvents(scope: Scope, past = false) {
  return useQuery({
    queryKey: [...KEY, scope, "events", past],
    retry: false,
    queryFn: async () =>
      scope === "gym"
        ? unwrap(await api.GET("/api/v1/gym/events", { params: { query: { past } } }))
        : unwrap(await api.GET("/api/v1/me/events", { params: { query: { past } } })),
  });
}

export function useSaveEvent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: S["EventCreate"] | S["EventUpdate"] }) =>
      id
        ? unwrap(await api.PATCH("/api/v1/gym/events/{event_id}", { params: { path: { event_id: id } }, body: body as S["EventUpdate"] }))
        : unwrap(await api.POST("/api/v1/gym/events", { body: body as S["EventCreate"] })),
    onSuccess: () => invalidate(qc),
  });
}

export function useEventAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, action, reason }: { id: string; action: "publish" | "cancel"; reason?: string }) =>
      action === "publish"
        ? unwrap(await api.POST("/api/v1/gym/events/{event_id}/publish", { params: { path: { event_id: id } } }))
        : unwrap(await api.POST("/api/v1/gym/events/{event_id}/cancel", { params: { path: { event_id: id } }, body: { reason: reason ?? "" } })),
    onSuccess: () => invalidate(qc),
  });
}

export function useRegistrations(eventId: string | null) {
  return useQuery({
    queryKey: [...KEY, "registrations", eventId],
    enabled: Boolean(eventId),
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/events/{event_id}/registrations", { params: { path: { event_id: eventId! } } })),
  });
}

export function useRegisterMember() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ eventId, memberId }: { eventId: string; memberId: string }) =>
      unwrap(await api.POST("/api/v1/gym/events/{event_id}/registrations", { params: { path: { event_id: eventId } }, body: { member_id: memberId } })),
    onSuccess: () => invalidate(qc),
  });
}

export function useSetRegistration() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ eventId, id, status }: { eventId: string; id: string; status: "registered" | "attended" | "cancelled" }) =>
      unwrapEmpty(
        await api.PATCH("/api/v1/gym/events/{event_id}/registrations/{registration_id}", {
          params: { path: { event_id: eventId, registration_id: id } },
          body: { status },
        }),
      ),
    onSuccess: () => invalidate(qc),
  });
}

export function useMyRegistration() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, register }: { id: string; register: boolean }) =>
      register
        ? unwrap(await api.POST("/api/v1/me/events/{event_id}/register", { params: { path: { event_id: id } } }))
        : unwrap(await api.POST("/api/v1/me/events/{event_id}/cancel", { params: { path: { event_id: id } } })),
    onSuccess: () => invalidate(qc),
  });
}

// --- competitions --------------------------------------------------------------------------

export function useCompetitions(scope: Scope) {
  return useQuery({
    queryKey: [...KEY, scope, "competitions"],
    retry: false,
    queryFn: async () => (scope === "gym" ? unwrap(await api.GET("/api/v1/gym/competitions")) : unwrap(await api.GET("/api/v1/me/competitions"))),
  });
}

export function useSaveCompetition() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: S["CompetitionCreate"] | S["CompetitionUpdate"] }) =>
      id
        ? unwrap(await api.PATCH("/api/v1/gym/competitions/{competition_id}", { params: { path: { competition_id: id } }, body: body as S["CompetitionUpdate"] }))
        : unwrap(await api.POST("/api/v1/gym/competitions", { body: body as S["CompetitionCreate"] })),
    onSuccess: () => invalidate(qc),
  });
}

export function useCompetitionAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, action, reason }: { id: string; action: "publish" | "cancel"; reason?: string }) =>
      action === "publish"
        ? unwrap(await api.POST("/api/v1/gym/competitions/{competition_id}/publish", { params: { path: { competition_id: id } } }))
        : unwrap(await api.POST("/api/v1/gym/competitions/{competition_id}/cancel", { params: { path: { competition_id: id } }, body: { reason: reason ?? "" } })),
    onSuccess: () => invalidate(qc),
  });
}

export function useLeaderboard(scope: Scope, id: string | null) {
  return useQuery({
    queryKey: [...KEY, scope, "leaderboard", id],
    enabled: Boolean(id),
    queryFn: async () =>
      scope === "gym"
        ? unwrap(await api.GET("/api/v1/gym/competitions/{competition_id}/leaderboard", { params: { path: { competition_id: id! } } }))
        : unwrap(await api.GET("/api/v1/me/competitions/{competition_id}/leaderboard", { params: { path: { competition_id: id! } } })),
  });
}

export function useParticipants(id: string | null) {
  return useQuery({
    queryKey: [...KEY, "participants", id],
    enabled: Boolean(id),
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/competitions/{competition_id}/participants", { params: { path: { competition_id: id! } } })),
  });
}

export function useScores(id: string | null) {
  return useQuery({
    queryKey: [...KEY, "scores", id],
    enabled: Boolean(id),
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/competitions/{competition_id}/scores", { params: { path: { competition_id: id! } } })),
  });
}

export function useAddScore() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: S["ScoreCreate"] }) =>
      unwrap(await api.POST("/api/v1/gym/competitions/{competition_id}/scores", { params: { path: { competition_id: id } }, body })),
    onSuccess: () => invalidate(qc),
  });
}

export function useVoidScore() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, entryId }: { id: string; entryId: string }) =>
      unwrapEmpty(await api.POST("/api/v1/gym/competitions/{competition_id}/scores/{entry_id}/void", { params: { path: { competition_id: id, entry_id: entryId } } })),
    onSuccess: () => invalidate(qc),
  });
}

export function useJoinCompetition() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, join }: { id: string; join: boolean }) =>
      join
        ? unwrap(await api.POST("/api/v1/me/competitions/{competition_id}/join", { params: { path: { competition_id: id } } }))
        : unwrap(await api.POST("/api/v1/me/competitions/{competition_id}/leave", { params: { path: { competition_id: id } } })),
    onSuccess: () => invalidate(qc),
  });
}

// --- achievements & privacy ----------------------------------------------------------------

export function useAchievements(state?: string, memberId?: string, enabled = true) {
  return useQuery({
    queryKey: [...KEY, "achievements", state ?? null, memberId ?? null],
    enabled,
    retry: false,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/achievements", { params: { query: { state, member_id: memberId } } })),
  });
}

export function useCreateAchievement() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["AchievementCreate"]) => unwrap(await api.POST("/api/v1/gym/achievements", { body })),
    onSuccess: () => invalidate(qc),
  });
}

export function useReviewAchievement() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, approve, note, remove }: { id: string; approve: boolean; note?: string; remove?: boolean }) =>
      remove
        ? unwrap(await api.POST("/api/v1/gym/achievements/{achievement_id}/remove", { params: { path: { achievement_id: id } } }))
        : unwrap(await api.POST("/api/v1/gym/achievements/{achievement_id}/review", { params: { path: { achievement_id: id } }, body: { approve, note: note || null } })),
    onSuccess: () => invalidate(qc),
  });
}

export function useWall(scope: Scope) {
  return useQuery({
    queryKey: [...KEY, scope, "wall"],
    retry: false,
    queryFn: async () =>
      scope === "gym" ? unwrap(await api.GET("/api/v1/gym/community/wall-of-fame")) : unwrap(await api.GET("/api/v1/me/community/wall-of-fame")),
  });
}

export function useMyAchievements() {
  return useQuery({ queryKey: [...KEY, "me", "achievements"], retry: false, queryFn: async () => unwrap(await api.GET("/api/v1/me/achievements")) });
}

export function useSubmitAchievement() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["MyAchievementCreate"]) => unwrap(await api.POST("/api/v1/me/achievements", { body })),
    onSuccess: () => invalidate(qc),
  });
}

export function useAchievementConsent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, consent }: { id: string; consent: boolean }) =>
      unwrap(await api.POST("/api/v1/me/achievements/{achievement_id}/consent", { params: { path: { achievement_id: id } }, body: { consent } })),
    onSuccess: () => invalidate(qc),
  });
}

export function usePrivacy() {
  return useQuery({ queryKey: [...KEY, "me", "privacy"], retry: false, queryFn: async () => unwrap(await api.GET("/api/v1/me/privacy")) });
}

export function useUpdatePrivacy() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["PrivacyUpdate"]) => unwrap(await api.PATCH("/api/v1/me/privacy", { body })),
    onSuccess: () => invalidate(qc),
  });
}

// --- formatting ----------------------------------------------------------------------------

export function eventWhen(e: { starts_at: string; ends_at: string }): string {
  const s = new Date(e.starts_at);
  const end = new Date(e.ends_at);
  const day = s.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
  const t = (d: Date) => d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  return s.toDateString() === end.toDateString() ? `${day}, ${t(s)}–${t(end)}` : `${day} ${t(s)} – ${end.toLocaleDateString(undefined, { day: "numeric", month: "short" })} ${t(end)}`;
}

export const ACHIEVEMENT_STATE: Record<Achievement["state"], { label: string; tone: "success" | "warning" | "neutral" | "danger" | "info" }> = {
  awaiting_approval: { label: "Waiting for approval", tone: "warning" },
  awaiting_consent: { label: "Waiting for member consent", tone: "info" },
  public: { label: "On the Wall of Fame", tone: "success" },
  rejected: { label: "Not shown", tone: "neutral" },
  withdrawn: { label: "Consent withdrawn", tone: "neutral" },
};

export const PHASE_TONE: Record<Competition["phase"], "success" | "warning" | "neutral" | "danger" | "info"> = {
  running: "success",
  upcoming: "info",
  finished: "neutral",
  draft: "warning",
  cancelled: "danger",
};
