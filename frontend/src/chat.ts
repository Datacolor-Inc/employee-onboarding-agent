import type { AgentEvent, Source } from "./types";

export interface ToolRun {
  id: string;
  label: string;
  system: string;
  name: string;
  changes: boolean;
  args: Record<string, unknown>;
  status: string; // "running" until the result arrives
  summary: string;
  result?: Record<string, unknown>;
  milliseconds?: number;
}

/** What the agent did, in order: it can speak, use tools, then speak again. */
export type Part = { kind: "text"; step: number; text: string } | { kind: "tools"; step: number; tools: ToolRun[] };

export interface Exchange {
  id: string;
  question: string;
  parts: Part[];
  sources: Source[];
  state: "running" | "done" | "error" | "stopped";
  error?: string;
  seconds?: number;
}

export const newExchange = (id: string, question: string): Exchange => ({
  id,
  question,
  parts: [],
  sources: [],
  state: "running",
});

export const toolsOf = (exchange: Exchange): ToolRun[] =>
  exchange.parts.flatMap((part) => (part.kind === "tools" ? part.tools : []));

function mapTools(parts: Part[], change: (tool: ToolRun) => ToolRun): Part[] {
  return parts.map((part) => (part.kind === "tools" ? { ...part, tools: part.tools.map(change) } : part));
}

export function applyEvent(exchange: Exchange, event: AgentEvent): Exchange {
  const { parts } = exchange;
  const last = parts.at(-1);
  switch (event.type) {
    case "started":
      return exchange;
    case "text": {
      const joined = last?.kind === "text" && last.step === event.step;
      const text = joined ? last.text + event.text : event.text;
      const part: Part = { kind: "text", step: event.step, text };
      return { ...exchange, parts: [...(joined ? parts.slice(0, -1) : parts), part] };
    }
    case "tool_started": {
      const { id, label, system, name, changes, args, step } = event;
      const tool: ToolRun = { id, label, system, name, changes, args, status: "running", summary: "" };
      const joined = last?.kind === "tools" && last.step === step;
      const part: Part = { kind: "tools", step, tools: joined ? [...last.tools, tool] : [tool] };
      return { ...exchange, parts: [...(joined ? parts.slice(0, -1) : parts), part] };
    }
    case "tool_finished": {
      const { id, status, summary, result, milliseconds } = event;
      return {
        ...exchange,
        parts: mapTools(parts, (tool) => (tool.id === id ? { ...tool, status, summary, result, milliseconds } : tool)),
      };
    }
    case "sources":
      return { ...exchange, sources: event.sources };
    case "done":
      return { ...exchange, state: "done", seconds: event.seconds };
    case "error":
      return finish(exchange, "error", event.message);
  }
}

/** Close an exchange early. A tool with no result is shown as unconfirmed, never as done. */
export function finish(exchange: Exchange, state: "error" | "stopped", message?: string): Exchange {
  if (exchange.state !== "running") return exchange;
  const parts = mapTools(exchange.parts, (tool) =>
    tool.status === "running" ? { ...tool, status: "error", summary: "No result received" } : tool,
  );
  return { ...exchange, state, parts, error: message };
}
