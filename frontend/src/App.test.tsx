import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { announce } from "./lib";

const DEMO = {
  now: "2027-02-26T08:45:00-08:00",
  outages: { hr: false, identity: false, training: false, tickets: false },
  steps: [{ id: "grant_access", label: "IT assigns Ledger reports", done: false }],
  ticket_system: "mock",
  ticket_systems: ["mock"],
  model: "test-model",
};
const hire = (id: string, name: string) => ({
  employee_id: id, name, job_code: "FIN-RA2", job_title: "Accountant", department: "Finance", manager: "Dana Brooks",
  start_date: "2027-03-01", work_state: "CA", work_mode: "Hybrid",
});
const HIRES = [hire("H-10482", "Jordan Lee"), hire("H-10495", "Alex Chen")];

let ticketStatus: string;
let snapshots: number;
let push: (event: object) => void;
let close: () => void;

const snapshot = (id: string) => ({
  now: DEMO.now,
  hire: HIRES.find((h) => h.employee_id === id),
  readiness: {
    status: "gap", summary: "Missing: Ledger reports.", missing: ["Ledger reports"], evidence_id: "INV-71", owner: "IT Access",
    confirmed: 0, tools: [{ entitlement: "Ledger reports", state: "missing", receipt_id: null }],
  },
  training: { complete: false, courses: [{ course: "Role course", verified: false, completion_id: null, note: "" }] },
  courses: ["Data privacy", "Role course"].map((course) => ({ course, due: "2027-03-05", status: "not_started", completion_id: null })),
  permissions: [], reviews: [], problems: {},
  ticket: { key: "IT-1", summary: "Set up", status: ticketStatus, is_closed: ticketStatus === "Done", url: null, latest_comment: null },
});

beforeEach(() => {
  window.location.hash = "";
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue();
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  ticketStatus = "Done";
  snapshots = 0;
  vi.stubGlobal("fetch", (url: string, options?: RequestInit) => {
    const json = (data: unknown) => Promise.resolve(new Response(JSON.stringify(data)));
    if (url === "/api/hires") return json(HIRES);
    if (url.startsWith("/api/evidence")) return json([]);
    if (url.startsWith("/api/hires/")) {
      snapshots += 1;
      return json(snapshot(url.slice(11)));
    }
    if (url === "/api/chat") {
      const body = new ReadableStream<Uint8Array>({
        start(c) {
          push = (event) => c.enqueue(new TextEncoder().encode(`data: ${JSON.stringify(event)}\n\n`));
          close = () => c.close();
          options?.signal?.addEventListener("abort", () => c.error(new DOMException("Aborted", "AbortError")));
        },
      });
      return Promise.resolve(new Response(body));
    }
    return json(DEMO);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const tool = (name: string, employee_id: string, status = "ok") => {
  push({ type: "tool_started", id: "t", step: 1, name, label: name, system: "Identity", changes: false, args: { employee_id } });
  push({ type: "tool_finished", id: "t", status, summary: "s", result: {}, milliseconds: 1 });
};
const openTeam = async () => {
  render(<App />);
  await screen.findByRole("heading", { name: "Welcome, Jordan" });
  fireEvent.click(screen.getByRole("button", { name: "IT and People team" }));
};
const start = async () => {
  await openTeam();
  fireEvent.click(await screen.findByRole("button", { name: /Check readiness/ }));
  await screen.findByRole("button", { name: "Stop" });
};

it("reveals access only after this person's identity check", async () => {
  await start();
  tool("get_access", "H-10495");
  await screen.findByRole("button", { name: /get_access/ });
  expect(screen.queryByText("Missing")).toBeNull();
  tool("get_access", "H-10482");
  expect(await screen.findByText("Missing")).toBeTruthy();
});

it("refreshes the page after Stop", async () => {
  await start();
  const before = snapshots;
  ticketStatus = "Reopened";
  fireEvent.click(screen.getByRole("button", { name: "Stop" }));
  expect(await screen.findByText("Reopened")).toBeTruthy();
  expect(snapshots).toBeGreaterThan(before);
  expect(screen.getByText(/^Stopped\./)).toBeTruthy();
});

it("reports a connection that closes early", async () => {
  await start();
  push({ type: "text", step: 1, text: "Half" });
  close();
  expect(await screen.findByText("The connection closed before the answer was complete.")).toBeTruthy();
});

it("blocks a second question on another screen until the first is done", async () => {
  await start();
  fireEvent.click(screen.getByRole("button", { name: "New hire" }));
  const button = () => screen.getByRole("button", { name: /Plan your first day/ }) as HTMLButtonElement;
  expect(button().disabled).toBe(true);
  push({ type: "done", seconds: 1 });
  close();
  await waitFor(() => expect(button().disabled).toBe(false));
});

it("keeps presenter tools and the simulation label off the main screen", async () => {
  await openTeam();
  expect(screen.queryByText(/simulation|demo controls|presenter|reset the demo/i)).toBeNull();
});

it("shows presenter controls on their own page", async () => {
  window.location.hash = "#presenter";
  render(<App />);
  expect(await screen.findByRole("button", { name: "Reset the demo" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "IT assigns Ledger reports" })).toBeTruthy();
});

it("follows a presenter reset made in another tab", async () => {
  await start();
  tool("get_access", "H-10482");
  await screen.findByText("Missing");
  announce("reset");
  await waitFor(() => expect(screen.queryByText("Missing")).toBeNull());
  expect(screen.queryByRole("button", { name: /get_access/ })).toBeNull();
});

it("welcomes a new hire with help they can click, and shows no one else", async () => {
  render(<App />);
  expect(await screen.findByRole("heading", { name: "Welcome, Jordan" })).toBeTruthy();
  expect(screen.getByRole("list", { name: "What I can help with" }).children).toHaveLength(4);
  expect(screen.queryByText("Alex Chen")).toBeNull();
  expect(screen.queryByText(/INV-|FIN-RA2|H-10482/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /Fix missing access/ }));
  expect(await screen.findByText("I didn't get my access.", { selector: "p" })).toBeTruthy();
});

it("starts one conversation again and brings the welcome back", async () => {
  await start();
  const restart = () => screen.getByRole("button", { name: "New conversation" }) as HTMLButtonElement;
  expect(restart().disabled).toBe(true);
  push({ type: "done", seconds: 1 });
  close();
  await waitFor(() => expect(restart().disabled).toBe(false));
  fireEvent.click(restart());
  expect(await screen.findByRole("button", { name: /Check readiness/ })).toBeTruthy();
});

it("counts all courses for the new hire and only the role's for the team", async () => {
  render(<App />);
  expect(await screen.findByText("0 of 2 complete")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "IT and People team" }));
  expect(await screen.findByText("0 of 1 complete")).toBeTruthy();
});

it("switches the new hire from the profile menu", async () => {
  render(<App />);
  fireEvent.keyDown(await screen.findByRole("button", { name: "Switch profile, now Jordan Lee" }), { key: "Enter" });
  expect(screen.getByRole("menuitemradio", { name: /Jordan Lee/ }).getAttribute("aria-checked")).toBe("true");
  fireEvent.click(screen.getByRole("menuitemradio", { name: /Alex Chen/ }));
  expect(await screen.findByRole("heading", { name: "Welcome, Alex" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Switch profile, now Alex Chen" })).toBeTruthy();
});

it("opens a course video from its address and returns to the assistant", async () => {
  window.location.hash = "#courses/data-privacy";
  const { container } = render(<App />);
  expect(await screen.findByRole("heading", { name: "Data privacy", level: 1 })).toBeTruthy();
  expect(container.querySelector("source")!.getAttribute("src")).toBe("/courses/data-privacy.mp4");
  expect(container.querySelector("track")!.getAttribute("src")).toBe("/courses/data-privacy.vtt");
  expect(await screen.findByRole("link", { name: "Data privacy", current: false })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Back to the assistant" }));
  expect(await screen.findByRole("heading", { name: "Welcome, Jordan" })).toBeTruthy();
  expect(window.location.hash).toBe("");
});

it("keeps the conversation while a course video is open", async () => {
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: /Keep up with training/ }));
  await screen.findByRole("button", { name: "Stop" });
  window.location.hash = "#courses/data-privacy";
  expect(await screen.findByRole("heading", { name: "Data privacy", level: 1 })).toBeTruthy();
  push({ type: "text", step: 1, text: "Six courses." });
  push({ type: "done", seconds: 1 });
  close();
  fireEvent.click(screen.getByRole("button", { name: "Back to the assistant" }));
  expect(await screen.findByText("Six courses.")).toBeTruthy();
});

it("ignores an address for a course that does not exist", async () => {
  window.location.hash = "#courses/nothing";
  render(<App />);
  expect(await screen.findByRole("heading", { name: "Welcome, Jordan" })).toBeTruthy();
});

it("starts a video at the moment in its address, and from the transcript", async () => {
  window.location.hash = "#courses/data-privacy?t=20";
  const { container } = render(<App />);
  await screen.findByRole("heading", { name: "Data privacy", level: 1 });
  const video = container.querySelector("video")!;
  expect(video.currentTime).toBe(20);
  expect(video.play).toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: /Share it safely/ }));
  expect(Math.floor(video.currentTime)).toBe(35);
});

it("does not start a video by itself without a moment", async () => {
  window.location.hash = "#courses/data-privacy";
  const { container } = render(<App />);
  await screen.findByRole("heading", { name: "Data privacy", level: 1 });
  expect(container.querySelector("video")!.play).not.toHaveBeenCalled();
});
