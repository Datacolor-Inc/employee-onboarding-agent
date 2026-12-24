export type View = "operations" | "new_hire" | "manager";
export type System = "hr" | "identity" | "training" | "tickets";

export interface Hire {
  employee_id: string;
  name: string;
  job_code: string;
  job_title: string;
  department: string;
  manager: string;
  start_date: string;
  work_state: string;
  work_mode: string;
}

export interface Ticket {
  key: string;
  summary: string;
  status: string;
  is_closed: boolean;
  url: string | null;
  latest_comment: string | null;
}

export type ToolState = "missing" | "assigned" | "awaiting_sign_in" | "verified" | "active_early" | "active_late" | "unverified";
export type ReadinessStatus = "role_unresolved" | "unverified" | "gap" | "staged" | "awaiting_sign_in" | "ready";
export type PermissionState = "unverified" | "held" | "eligible" | "active" | "mismatch";

export interface Readiness {
  status: ReadinessStatus;
  summary: string;
  tools: { entitlement: string; state: ToolState; receipt_id: string | null }[];
  missing: string[];
  evidence_id: string | null;
  owner: string | null;
  confirmed: number;
}

export interface Snapshot {
  now: string;
  hire: Hire | null;
  readiness: Readiness | null;
  training: {
    complete: boolean;
    courses: { course: string; verified: boolean; completion_id: string | null; note: string }[];
  } | null;
  courses: { course: string; due: string; status: string; completion_id: string | null }[];
  permissions: { entitlement: string; state: PermissionState; note: string; receipt_id: string | null }[];
  ticket: Ticket | null;
  reviews: { key: string; entitlement: string; outcome: string; rule: string; owner: string; reason: string }[];
  problems: Partial<Record<System, string>>;
}

export interface DemoState {
  now: string;
  outages: Record<System, boolean>;
  steps: { id: string; label: string; done: boolean }[];
  ticket_system: "jira" | "mock";
  ticket_systems: string[];
  model: string;
  warning?: string | null;
}

export interface EvidenceEvent {
  id: number;
  at: string;
  employee_id: string | null;
  actor: string;
  kind: string;
  title: string;
  detail: string;
  outcome: string;
  rule: string | null;
  reference: string | null;
}

export interface Source {
  citation: string;
  verified: boolean;
  heading?: string;
  text?: string;
  owner?: string;
  version?: string;
  effective?: string;
  video_url?: string | null; // set when the source is a moment in a course video
}

export type AgentEvent =
  | { type: "started" }
  | { type: "text"; step: number; text: string }
  | {
      type: "tool_started";
      id: string;
      step: number;
      name: string;
      label: string;
      system: string;
      changes: boolean;
      args: Record<string, unknown>;
    }
  | {
      type: "tool_finished";
      id: string;
      status: string;
      summary: string;
      result: Record<string, unknown>;
      milliseconds: number;
    }
  | { type: "sources"; sources: Source[] }
  | { type: "done"; seconds: number }
  | { type: "error"; message: string };
