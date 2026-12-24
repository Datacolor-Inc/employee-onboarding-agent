import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { readEvents } from "./api";
import { applyEvent, finish, newExchange, toolsOf, type Exchange, type ToolRun } from "./chat";
import { RichText, withoutHalfMarkup } from "./components/RichText";
import { StreamedText } from "./components/StreamedText";
import { ToolCall } from "./components/ToolCall";
import { countdown, longDate, storyTime } from "./format";
import type { AgentEvent } from "./types";

afterEach(cleanup);

const started = (id: string): AgentEvent => ({
  type: "tool_started", id, step: 1, name: "get_access", label: "Check actual access", system: "Identity", changes: false, args: {},
});
const run = (...events: AgentEvent[]): Exchange => events.reduce(applyEvent, newExchange("1", "q"));

describe("event stream", () => {
  it("handles chunks cut anywhere, including inside a character", async () => {
    const bytes = new TextEncoder().encode(
      ['{"type":"text","step":1,"text":"é § ok"}', '{"type":"done","seconds":1}'].map((d) => `event: x\ndata: ${d}\n\n`).join(""),
    );
    for (const size of [1, 3, 7, 1000]) {
      const body = new ReadableStream<Uint8Array>({
        start(c) {
          for (let i = 0; i < bytes.length; i += size) c.enqueue(bytes.slice(i, i + size));
          c.close();
        },
      });
      const seen: AgentEvent[] = [];
      for await (const event of readEvents(body)) seen.push(event);
      expect(seen).toEqual([{ type: "text", step: 1, text: "é § ok" }, { type: "done", seconds: 1 }]);
    }
  });
});

describe("chat state", () => {
  it("matches results to the right tool when they finish out of order", () => {
    const result = { type: "tool_finished", status: "ok", summary: "B done", result: {}, milliseconds: 5 } as const;
    const chat = run(started("a"), started("b"), { ...result, id: "b" });
    expect(toolsOf(chat).map((t) => t.status)).toEqual(["running", "ok"]);
  });
  it("keeps speech and tools in the order they happened", () => {
    const chat = run(
      { type: "text", step: 1, text: "Checking" }, started("a"), started("b"),
      { type: "text", step: 2, text: "Not " }, { type: "text", step: 2, text: "ready" },
    );
    expect(chat.parts.map((p) => (p.kind === "text" ? p.text : p.tools.length))).toEqual(["Checking", 2, "Not ready"]);
  });
  it("never shows an unfinished tool as done", () => {
    const chat = finish(run(started("a")), "stopped");
    expect(toolsOf(chat)[0]).toMatchObject({ status: "error", summary: "No result received" });
  });
  it("does not overwrite a finished answer", () => {
    expect(finish(run({ type: "done", seconds: 2 }), "error", "closed").state).toBe("done");
  });
});

describe("answer text", () => {
  const source = { citation: "Finance close guide § 2.1", verified: true, text: "t" };
  it("renders HTML as plain text", () => {
    const { container } = render(<RichText text={'<img src=x onerror="alert(1)"> **bold**\n- one\n- two'} sources={[]} onSource={vi.fn()} />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("strong")?.textContent).toBe("bold");
    expect(container.querySelectorAll("li")).toHaveLength(2);
  });
  it("shows italics but leaves lone asterisks alone", () => {
    const { container } = render(<RichText text="Take *Segregation of duties* now. 2 * 3 * 4" sources={[]} onSource={vi.fn()} />);
    expect(container.querySelectorAll("em")).toHaveLength(1);
    expect(container.textContent).toBe("Take Segregation of duties now. 2 * 3 * 4");
  });
  it("links only verified citations", () => {
    const open = vi.fn();
    render(<RichText text="A [Finance close guide § 2.1]. B [Fake guide § 9.9]." sources={[source]} onSource={open} />);
    fireEvent.click(screen.getByRole("button", { name: "Finance close guide § 2.1" }));
    expect(open).toHaveBeenCalledWith(source);
    expect(screen.getAllByRole("button")).toHaveLength(1);
  });
  it("still shows citations it cannot match", () => {
    const { container } = render(<RichText text="[Finance close guide § 2.1, § 9.9] [Policy v2 § 9]" sources={[source]} onSource={vi.fn()} />);
    expect([...container.querySelectorAll("[data-unlinked]")].map((e) => e.textContent)).toEqual(["Finance close guide § 9.9", "Policy v2 § 9"]);
  });
  it("hides markup that has only half arrived", () => {
    expect(withoutHalfMarkup("See [Finance close")).toBe("See ");
    expect(withoutHalfMarkup("Now **bo")).toBe("Now bo");
    expect(withoutHalfMarkup("**a** and **b")).toBe("**a** and b");
    expect(withoutHalfMarkup("**a** [G § 1]")).toBe("**a** [G § 1]");
    for (const half of ["Watch [Data", "Watch [Data privacy]", "Watch [Data privacy](/#cou"]) {
      expect(withoutHalfMarkup(half)).toBe("Watch ");
    }
    expect(withoutHalfMarkup("Watch [Data privacy](/#courses/data-privacy)")).toContain("](/#courses/data-privacy)");
  });
});

describe("streaming", () => {
  const text = "Jordan is not ready to start. ".repeat(4).trim();
  it("reveals live text letter by letter, then all of it", async () => {
    const { container } = render(<StreamedText text={text} sources={[]} live onSource={vi.fn()} />);
    expect(container.textContent).toBe("");
    const lengths = new Set<number>();
    await waitFor(
      () => {
        lengths.add(container.textContent!.length);
        expect(container.textContent).toBe(text);
      },
      { timeout: 4000, interval: 20 },
    );
    expect(lengths.size).toBeGreaterThan(5);
  });
  it("does not replay an answer that was already finished", () => {
    const { container } = render(<StreamedText text={text} sources={[]} live={false} onSource={vi.fn()} />);
    expect(container.textContent).toBe(text);
  });
});

describe("tool calls", () => {
  const tool: ToolRun = {
    id: "1", label: "Reopen ticket", system: "Service desk", name: "reopen_ticket", changes: true, status: "changed",
    summary: "IT-1 is now Reopened", milliseconds: 9, args: { ticket_key: "IT-1", message: "Draft wording." },
    result: { tools: [{ name: "<b>Email</b>", state: "assigned" }], ticket: { key: "IT-1", latest_comment: "[Onboarding agent] Please assign Ledger reports. Verified: identity check INV-71." }, note: null },
  };
  it("shows the ticket message without opening the call", () => {
    render(<ToolCall tool={tool} />);
    expect(screen.getByText("Please assign Ledger reports.")).toBeTruthy();
    expect(screen.queryByText("Request")).toBeNull();
  });
  it("opens to a readable payload, with JSON one click away", () => {
    const { container } = render(<ToolCall tool={tool} />);
    fireEvent.click(screen.getByRole("button", { name: /Reopen ticket/ }));
    expect(screen.getByText("Ticket key")).toBeTruthy();
    expect(screen.getByText("<b>Email</b>")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "JSON" }));
    const blocks = [...container.querySelectorAll("pre")].map((e) => JSON.parse(e.textContent!));
    expect(blocks).toEqual([tool.args, tool.result]);
  });
});

describe("dates", () => {
  it("counts down to the first day", () => {
    const at = (day: string) => countdown(`${day}T08:45:00-08:00`, "2027-03-01");
    expect(["2027-02-26", "2027-02-28", "2027-03-01", "2027-03-08"].map(at)).toEqual([
      "Starts in 3 days", "Starts tomorrow", "Starts today", "Started",
    ]);
  });
  it("shows story dates and times as written", () => {
    expect(longDate("2027-03-01")).toBe("Mon, Mar 1, 2027");
    expect(storyTime("2027-02-26T08:45:00-08:00")).toBe("8:45 AM");
    expect(storyTime("2027-03-05T12:00:00-08:00")).toBe("12:00 PM");
  });
});

describe("course links in replies", () => {
  it("links to our own course pages", () => {
    render(<RichText text="- [Data privacy](/#courses/data-privacy), due Mar 12" sources={[]} onSource={vi.fn()} />);
    expect(screen.getByRole("link", { name: "Data privacy" }).getAttribute("href")).toBe("/#courses/data-privacy");
  });

  it.each(["https://evil.test/#courses/data-privacy", "javascript:alert", "/#courses/unknown", "/#presenter", "//evil.test"])(
    "never links to %s",
    (url) => {
      const { container } = render(<RichText text={`See [Data privacy](${url}) now`} sources={[]} onSource={vi.fn()} />);
      expect(container.querySelector("a")).toBeNull();
      expect(container.textContent).toBe("See Data privacy now");
    },
  );
});

describe("video citations", () => {
  const source = { citation: "Data privacy video § 2", verified: true, video_url: "/#courses/data-privacy?t=20" };
  it("opens the video at the cited moment", () => {
    render(<RichText text="Ask first [Data privacy video § 2]." sources={[source]} onSource={vi.fn()} />);
    const link = screen.getByRole("link", { name: "Data privacy video at 0:20" });
    expect(link.getAttribute("href")).toBe("/#courses/data-privacy?t=20");
  });
  it("does not link a video part that was never retrieved", () => {
    const { container } = render(<RichText text="Ask [Data privacy video § 9]." sources={[source]} onSource={vi.fn()} />);
    expect(container.querySelector("a")).toBeNull();
  });
});
