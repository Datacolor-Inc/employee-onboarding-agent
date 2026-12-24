import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { EvidenceEvent, Hire, Snapshot } from "../types";

/** Loads the selected person's records and keeps them current. */
export function useOnboarding(initialEmployee: string) {
  const [employeeId, setEmployeeId] = useState(initialEmployee);
  const [hires, setHires] = useState<Hire[]>([]);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [events, setEvents] = useState<EvidenceEvent[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const latest = useRef(0);
  const current = useRef(employeeId);
  current.current = employeeId;

  const refresh = useCallback(async () => {
    const id = current.current;
    const request = ++latest.current;
    try {
      const [view, log] = await Promise.all([api.snapshot(id), api.evidence(id)]);
      // A slower, older answer must not replace a newer one.
      if (request !== latest.current || id !== current.current) return;
      setSnapshot(view);
      setEvents(log);
      setProblem(null);
    } catch (error) {
      if (request === latest.current) setProblem(error instanceof Error ? error.message : "Something went wrong.");
    }
  }, []);

  useEffect(() => {
    api.hires().then(setHires, () => undefined);
  }, []);
  useEffect(() => {
    setSnapshot(null);
    void refresh();
  }, [employeeId, refresh]);

  return { employeeId, setEmployeeId, hires, snapshot, events, problem, refresh };
}
