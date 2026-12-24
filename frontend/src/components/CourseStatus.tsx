import type { Snapshot } from "../types";
import { Badge } from "./ui";

const LABELS: Record<string, string> = { not_started: "Not started", in_progress: "In progress" };

/** A pass counts only once it has its own completion ID. */
export function CourseStatus({ course, mine }: { course: Snapshot["courses"][number]; mine: boolean }) {
  if (course.status !== "passed") {
    return <span className="shrink-0 whitespace-nowrap text-muted">{LABELS[course.status] ?? course.status}</span>;
  }
  if (course.completion_id) return <Badge tone="good">Passed</Badge>;
  return <Badge tone="warn">{mine ? "Being confirmed" : "No completion ID"}</Badge>;
}
