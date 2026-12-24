import { CirclePlay, ExternalLink } from "lucide-react";
import type { ReactNode } from "react";
import { courseLink, courseNamed } from "../courses";
import { countdown, longDate, PERMISSION, READINESS, resultLabel, shortDate, TOOL_STATE } from "../format";
import { splitComment } from "../lib";
import type { PermissionState, Snapshot, View } from "../types";
import { CourseStatus } from "./CourseStatus";
import { Badge, Card, Notice } from "./ui";

const Row = ({ children }: { children: ReactNode }) => (
  <li className="flex items-start justify-between gap-3 border-t border-line py-2 first:border-0">{children}</li>
);
const Empty = ({ children }: { children: ReactNode }) => <p className="text-sm text-muted">{children}</p>;

function Person({ snapshot, checked }: { snapshot: Snapshot; checked?: boolean }) {
  const { hire, readiness } = snapshot;
  if (!hire) return <Card title="New hire"><Empty>The HR record is not available right now.</Empty></Card>;
  const [label, tone] = readiness ? READINESS[readiness.status] : (["Unverified", "warn"] as const);
  const facts = [
    ["Role", `${hire.job_title} (${hire.job_code})`],
    ["Manager", hire.manager],
    ["Location", `${hire.work_state}, ${hire.work_mode.toLowerCase()}`],
    ["Starts", longDate(hire.start_date)],
  ];
  return (
    <Card
      title={hire.name}
      aside={checked !== undefined && (checked ? <Badge tone={tone}>{label}</Badge> : <Badge tone="neutral">Not checked</Badge>)}
    >
      <dl className="grid grid-cols-[5rem_1fr] gap-y-1 text-sm">
        {facts.map(([name, value]) => (
          <div key={name} className="contents">
            <dt className="text-muted">{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {checked && readiness && (
        <div className="mt-3">
          <Notice tone={tone}>{readiness.summary}</Notice>
        </div>
      )}
    </Card>
  );
}

function StartCard({ snapshot: { hire, now } }: { snapshot: Snapshot }) {
  if (!hire) return <Card title="Your start"><Empty>Your details are not available right now.</Empty></Card>;
  return (
    <Card title={countdown(now, hire.start_date)}>
      <dl className="grid grid-cols-[5rem_1fr] gap-y-1 text-sm">
        <dt className="text-muted">First day</dt>
        <dd>{longDate(hire.start_date)}</dd>
        <dt className="text-muted">Role</dt>
        <dd>{hire.job_title}</dd>
        <dt className="text-muted">Manager</dt>
        <dd>{hire.manager}</dd>
      </dl>
    </Card>
  );
}

function TicketCard({ snapshot: { ticket, problems }, mine }: { snapshot: Snapshot; mine: boolean }) {
  const comment = ticket?.latest_comment ? splitComment(ticket.latest_comment) : null;
  return (
    <Card
      title={mine ? "Your IT request" : "IT request"}
      aside={ticket && <Badge tone={ticket.is_closed ? "neutral" : "info"}>{ticket.status}</Badge>}
    >
      {ticket ? (
        <div className="space-y-2 text-sm">
          <p>
            {ticket.url ? (
              <a href={ticket.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium text-info hover:underline">
                {ticket.key}
                <ExternalLink size={13} />
              </a>
            ) : (
              <strong className="font-medium">{ticket.key}</strong>
            )}{" "}
            {mine ? "Set up your day-one access" : ticket.summary}
          </p>
          {mine ? (
            <p className="text-muted">
              {ticket.is_closed ? "IT marked this as done. Tell me if something is still missing." : "IT has this request and it is still open."}
            </p>
          ) : (
            comment && (
              <blockquote className="space-y-1.5 border-l-2 border-line pl-3 text-muted">
                <p>{comment.message}</p>
                {comment.facts && <p className="text-[13px]">{comment.facts}</p>}
              </blockquote>
            )
          )}
        </div>
      ) : (
        <Empty>{problems.tickets ? "The service desk is not responding." : "There is no IT request yet."}</Empty>
      )}
    </Card>
  );
}

function Access({ snapshot, checked, mine }: { snapshot: Snapshot; checked: boolean; mine: boolean }) {
  const { readiness, hire } = snapshot;
  const known = checked && readiness && readiness.status !== "unverified";
  return (
    <Card
      title={mine ? "Your day-one tools" : "Day-one tools"}
      aside={
        !!readiness?.tools.length && (
          <span className="text-sm text-muted">
            {known ? `${readiness.confirmed} of ${readiness.tools.length} set up` : !checked && "Not checked yet"}
          </span>
        )
      }
    >
      {readiness?.tools.length ? (
        <ul className="text-sm">
          {readiness.tools.map((tool) => {
            const [text, tone] = TOOL_STATE[tool.state];
            return (
              <Row key={tool.entitlement}>
                <span>
                  {tool.entitlement}
                  {!mine && checked && tool.receipt_id && <span className="block text-[13px] text-muted">{tool.receipt_id}</span>}
                </span>
                {checked && <Badge tone={tone}>{text}</Badge>}
              </Row>
            );
          })}
        </ul>
      ) : (
        <Empty>
          {mine
            ? "Your tools are not listed yet. People Operations can help."
            : hire
            ? "This job code has no approved access profile, so required access is unknown."
            : "The HR system is not responding, so the role is unknown."}
        </Empty>
      )}
    </Card>
  );
}

/** The course name, linked to its video when there is one. */
function CourseName({ title }: { title: string }) {
  const course = courseNamed(title);
  if (!course) return title;
  return (
    <a href={courseLink(course)} className="inline-flex items-start gap-1.5 hover:text-info hover:underline">
      <CirclePlay size={16} aria-hidden="true" className="mt-0.5 shrink-0 text-info" />
      {title}
    </a>
  );
}

function Training({ snapshot, mine }: { snapshot: Snapshot; mine: boolean }) {
  const required = new Set(snapshot.training?.courses.map((c) => c.course));
  // A new hire sees every course, as the assistant lists them. Others see the ones that unlock work in this role.
  const courses = snapshot.courses
    .filter((c) => mine || !required.size || required.has(c.course))
    .sort((a, b) => a.due.localeCompare(b.due));
  return (
    <Card
      title={mine ? "Your training" : required.size ? "Role training" : "Training"}
      aside={
        courses.length > 0 && (
          <span className="text-sm text-muted">
            {courses.filter((c) => c.status === "passed" && c.completion_id).length} of {courses.length} complete
          </span>
        )
      }
    >
      {courses.length ? (
        <ul className="text-sm">
          {courses.map((course) => (
            <Row key={course.course}>
              <span>
                <CourseName title={course.course} />
                <span className="block text-[13px] text-muted">
                  Due {shortDate(course.due)}
                  {!mine && course.completion_id && `, ${course.completion_id}`}
                </span>
              </span>
              <CourseStatus course={course} mine={mine} />
            </Row>
          ))}
        </ul>
      ) : (
        <Empty>Training records are not available right now.</Empty>
      )}
    </Card>
  );
}

/** Why something is not open yet, in the new hire's words. */
const NOTE_FOR_NEW_HIRE: Record<PermissionState, string> = {
  held: "Opens once your courses are confirmed.",
  eligible: "Training confirmed. Waiting to be switched on.",
  active: "Ready to use.",
  unverified: "Can't be confirmed right now.",
  mismatch: "Being reviewed by the system owner.",
};

function Permissions({ snapshot, mine }: { snapshot: Snapshot; mine: boolean }) {
  if (!snapshot.permissions.length) return null;
  return (
    <Card title="Opens after training">
      <ul className="text-sm">
        {snapshot.permissions.map((permission) => {
          const [label, tone] = PERMISSION[permission.state];
          return (
            <Row key={permission.entitlement}>
              <span>
                {permission.entitlement}
                <span className="block text-[13px] text-muted">{mine ? NOTE_FOR_NEW_HIRE[permission.state] : permission.note}</span>
              </span>
              <Badge tone={tone}>{label}</Badge>
            </Row>
          );
        })}
      </ul>
    </Card>
  );
}

function Requests({ snapshot: { reviews } }: { snapshot: Snapshot }) {
  return (
    <Card title="Access requests">
      {reviews.length ? (
        <ul className="text-sm">
          {reviews.map((review) => {
            const [label, tone] = resultLabel(review.outcome === "allowed" ? "submitted" : review.outcome);
            return (
              <Row key={review.key}>
                <span>
                  {review.entitlement}
                  <span className="block text-[13px] text-muted">{review.reason}</span>
                  <span className="block text-[13px] text-muted">
                    {review.key}, rule {review.rule}, owner: {review.owner}
                  </span>
                </span>
                <Badge tone={tone}>{label}</Badge>
              </Row>
            );
          })}
        </ul>
      ) : (
        <Empty>No requests yet.</Empty>
      )}
    </Card>
  );
}

/** `checked` is false until the agent has read the identity system since the last change. */
export function Records({ view, snapshot, checked }: { view: View; snapshot: Snapshot; checked: boolean }) {
  if (view === "new_hire") {
    return (
      <>
        <StartCard snapshot={snapshot} />
        <Access snapshot={snapshot} checked={checked} mine />
        <TicketCard snapshot={snapshot} mine />
        <Training snapshot={snapshot} mine />
        <Permissions snapshot={snapshot} mine />
      </>
    );
  }
  return (
    <>
      <Person snapshot={snapshot} checked={view === "operations" ? checked : undefined} />
      {view === "manager" ? (
        <Requests snapshot={snapshot} />
      ) : (
        <>
          <TicketCard snapshot={snapshot} mine={false} />
          <Access snapshot={snapshot} checked={checked} mine={false} />
        </>
      )}
      <Training snapshot={snapshot} mine={false} />
      <Permissions snapshot={snapshot} mine={false} />
    </>
  );
}
