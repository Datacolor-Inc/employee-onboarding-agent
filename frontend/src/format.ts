import type { PermissionState, ReadinessStatus, ToolState } from "./types";

export type Tone = "good" | "warn" | "bad" | "neutral" | "info";

/** Dates such as 2027-03-01 have no time zone, so read them as they are written. */
function parts(iso: string) {
  const [year, month, day] = iso.slice(0, 10).split("-").map(Number);
  return new Date(year, month - 1, day);
}

export const longDate = (iso: string) =>
  parts(iso).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric" });

export const shortDate = (iso: string) => parts(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" });

/** "Starts in 3 days", counted from the story date. */
export function countdown(now: string, start: string) {
  const days = Math.round((parts(start).getTime() - parts(now).getTime()) / 86_400_000);
  if (days > 1) return `Starts in ${days} days`;
  if (days === 1) return "Starts tomorrow";
  return days === 0 ? "Starts today" : "Started";
}

/** Story time is Pacific. Show the clock time exactly as recorded, whatever the viewer's time zone. */
export function storyTime(iso: string) {
  const [hour, minute] = iso.slice(11, 16).split(":").map(Number);
  return `${hour % 12 || 12}:${String(minute).padStart(2, "0")} ${hour < 12 ? "AM" : "PM"}`;
}

export const TOOL_STATE: Record<ToolState, [string, Tone]> = {
  missing: ["Missing", "bad"],
  assigned: ["Active on start date", "info"],
  awaiting_sign_in: ["Awaiting first sign-in", "warn"],
  verified: ["Sign-in confirmed", "good"],
  active_early: ["Active too early", "bad"],
  active_late: ["Starts too late", "bad"],
  unverified: ["Unverified", "warn"],
};

export const READINESS: Record<ReadinessStatus, [string, Tone]> = {
  ready: ["Ready", "good"],
  staged: ["Access staged", "info"],
  awaiting_sign_in: ["Awaiting sign-in", "warn"],
  gap: ["Not ready", "bad"],
  unverified: ["Unverified", "warn"],
  role_unresolved: ["Role not recognized", "warn"],
};

export const PERMISSION: Record<PermissionState, [string, Tone]> = {
  held: ["On hold", "warn"],
  eligible: ["Eligible, not active", "info"],
  active: ["Active", "good"],
  unverified: ["Unverified", "warn"],
  mismatch: ["Released without proof", "bad"],
};

const RESULTS: Record<string, [string, Tone]> = {
  running: ["Running", "info"],
  ok: ["Done", "good"],
  changed: ["Changed", "good"],
  submitted: ["Sent", "good"],
  not_found: ["None found", "neutral"],
  no_action: ["No change", "neutral"],
  held: ["Held", "warn"],
  needs_owner: ["Needs owner", "warn"],
  blocked: ["Blocked", "bad"],
  error: ["No result", "warn"],
  allowed: ["Allowed", "good"],
};

export const resultLabel = (status: string): [string, Tone] => RESULTS[status] ?? [status, "neutral"];

/** A moment in a video, such as 1:05. */
export const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
