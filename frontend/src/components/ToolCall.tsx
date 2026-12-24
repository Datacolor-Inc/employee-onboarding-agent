import { ChevronRight } from "lucide-react";
import { Collapsible } from "radix-ui";
import type { ToolRun } from "../chat";
import { resultLabel, type Tone } from "../format";
import { cx, splitComment } from "../lib";
import { Payload } from "./Payload";

const DOT: Record<Tone, string> = {
  good: "bg-good",
  warn: "bg-[#fcbc00]",
  bad: "bg-bad",
  info: "bg-info animate-pulse",
  neutral: "bg-[#a6a6a6]",
};

/** What the ticket really says, taken from the result. The app may replace the agent's wording. */
function sentMessage(tool: ToolRun): string | null {
  const ticket = tool.result?.ticket as { latest_comment?: string } | undefined;
  return tool.status === "changed" && ticket?.latest_comment ? splitComment(ticket.latest_comment).message : null;
}

export function ToolCall({ tool }: { tool: ToolRun }) {
  const [label, tone] = resultLabel(tool.status);
  const message = sentMessage(tool);
  const showLabel = tone === "bad" || tone === "warn" || tool.changes;
  return (
    <Collapsible.Root asChild>
      <li className="animate-enter">
        <Collapsible.Trigger className="group -mx-2 grid w-[calc(100%+1rem)] grid-cols-[auto_minmax(0,1fr)_auto] items-baseline gap-x-2.5 rounded-md px-2 py-1 text-left hover:bg-tint/70">
          <span aria-hidden="true" className={cx("size-2 self-center rounded-full", DOT[tone])} />
          <span className="truncate">
            <span className="font-medium">{tool.label}</span>
            <span className="ml-2 text-sm text-muted">{tool.system}</span>
          </span>
          <span className="flex items-center gap-2 text-[13px] text-muted">
            <ChevronRight size={15} className="transition-transform group-data-[state=open]:rotate-90" />
          </span>
          <span aria-hidden="true" className="col-start-1 justify-self-center text-line">
            └
          </span>
          <span className="col-span-2 text-sm text-muted">
            {showLabel && tool.status !== "running" && (
              <span className={cx("mr-1.5 font-medium", tone === "bad" ? "text-bad" : tone === "warn" ? "text-warn" : "text-good")}>
                {label}.
              </span>
            )}
            {tool.summary || "Waiting for the system"}
          </span>
        </Collapsible.Trigger>
        {message && (
          <figure className="mt-1 mb-2 ml-4 rounded-md border border-line bg-white px-3 py-2 text-sm">
            <figcaption className="text-[13px] text-muted">Message sent to IT</figcaption>
            <blockquote>{message}</blockquote>
          </figure>
        )}
        <Collapsible.Content className="ml-4">
          <Payload request={tool.args} response={tool.result} />
        </Collapsible.Content>
      </li>
    </Collapsible.Root>
  );
}
