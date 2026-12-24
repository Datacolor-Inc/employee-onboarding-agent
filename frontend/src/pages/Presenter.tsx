import { Check } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { BrandLoader } from "../components/BrandLoader";
import { Button, Card, Notice } from "../components/ui";
import { longDate, storyTime } from "../format";
import { announce, type DemoMessage } from "../lib";
import type { DemoState, System } from "../types";

const SYSTEMS: [System, string][] = [
  ["identity", "Identity"],
  ["hr", "HR"],
  ["training", "Learning"],
  ["tickets", "Service desk"],
];

/** The presenter's private page. It stands in for IT, Learning and the ledger. The agent cannot use it. */
export function Presenter() {
  const [demo, setDemo] = useState<DemoState | null>(null);
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const run = useCallback(async (action: () => Promise<DemoState>, message?: DemoMessage) => {
    setWorking(true);
    setProblem(null);
    try {
      const state = await action();
      setDemo(state);
      setProblem(state.warning ?? null);
      if (message) announce(message);
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Something went wrong.");
    } finally {
      setWorking(false);
    }
  }, []);
  useEffect(() => void run(api.demo), [run]);

  const next = demo?.steps.find((step) => !step.done)?.id;
  return (
    <main className="mx-auto max-w-xl space-y-4 p-8">
      <header className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-navy">Presenter controls</h1>
          <p className="text-muted">
            {demo ? `Story date: ${longDate(demo.now)}, ${storyTime(demo.now)}` : "Loading"}
          </p>
        </div>
        {working && <BrandLoader size={32} />}
      </header>
      {problem && <Notice tone="bad">{problem}</Notice>}
      {demo && (
        <>
          <Card title="Story events for Jordan">
            <ol className="space-y-2">
              {demo.steps.map((step) => (
                <li key={step.id} className="flex items-center gap-3">
                  <Button
                    variant={step.id === next ? "primary" : "secondary"}
                    className="flex-1 justify-start!"
                    disabled={working || (step.done && step.id !== "day_one")}
                    onClick={() => void run(() => api.runStep(step.id), "changed")}
                  >
                    {step.label}
                  </Button>
                  <span className="w-5 text-good">{step.done && <Check size={18} aria-label="Done" />}</span>
                </li>
              ))}
            </ol>
          </Card>
          <Card title="Take a system offline">
            <div className="grid grid-cols-2 gap-2">
              {SYSTEMS.map(([system, label]) => (
                <label key={system} className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    className="size-4 accent-navy"
                    checked={demo.outages[system]}
                    disabled={working}
                    onChange={(event) => {
                      const down = event.target.checked;
                      void run(() => api.setOutage(system, down), "changed");
                    }}
                  />
                  {label} offline
                </label>
              ))}
            </div>
          </Card>
          <Card title="Ticket system">
            <div className="flex gap-6">
              {(["jira", "mock"] as const).map((backend) => (
                <label key={backend} className="flex items-center gap-2">
                  <input
                    type="radio"
                    name="tickets"
                    className="size-4 accent-navy"
                    checked={demo.ticket_system === backend}
                    disabled={working || !demo.ticket_systems.includes(backend)}
                    onChange={() => void run(() => api.setTickets(backend), "changed")}
                  />
                  {backend === "jira" ? "Jira" : "Built-in backup"}
                </label>
              ))}
            </div>
          </Card>
          <div className="flex items-center justify-between">
            <Button disabled={working} onClick={() => void run(api.reset, "reset")}>
              Reset the demo
            </Button>
            <span className="text-sm text-muted">Model: {demo.model}</span>
          </div>
        </>
      )}
    </main>
  );
}
