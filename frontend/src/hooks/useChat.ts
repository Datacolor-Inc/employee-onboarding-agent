import { useCallback, useEffect, useRef, useState } from "react";
import { ask } from "../api";
import { applyEvent, finish, newExchange, type Exchange } from "../chat";
import type { AgentEvent, View } from "../types";

export const chatKey = (view: View, employeeId: string) => `${view}:${employeeId}`;

/** Holds one conversation per view and employee, so switching screens never mixes or loses them. */
export function useChat(
  onEvent: (event: AgentEvent, tool?: { name: string; employeeId: unknown }) => void,
  onEnd: () => void,
) {
  const [chats, setChats] = useState<Record<string, Exchange[]>>({});
  const [running, setRunning] = useState<string | null>(null);
  const sessions = useRef<Record<string, string>>({});
  const controller = useRef<AbortController | null>(null);
  const listener = useRef(onEvent);
  listener.current = onEvent;
  const ended = useRef(onEnd);
  ended.current = onEnd;

  useEffect(() => () => controller.current?.abort(), []);

  const send = useCallback(async (view: View, employeeId: string, question: string) => {
    if (controller.current) return;
    const key = chatKey(view, employeeId);
    const abort = new AbortController();
    controller.current = abort;
    const id = crypto.randomUUID();
    const update = (change: (e: Exchange) => Exchange) =>
      setChats((all) => ({ ...all, [key]: (all[key] ?? []).map((e) => (e.id === id ? change(e) : e)) }));

    setRunning(key);
    setChats((all) => ({ ...all, [key]: [...(all[key] ?? []), newExchange(id, question)] }));
    const names = new Map<string, { name: string; employeeId: unknown }>();
    try {
      const session = (sessions.current[key] ??= crypto.randomUUID());
      const body = { session_id: session, view, employee_id: employeeId, message: question };
      for await (const event of ask(body, abort.signal)) {
        if (event.type === "tool_started") names.set(event.id, { name: event.name, employeeId: event.args.employee_id });
        update((e) => applyEvent(e, event));
        listener.current(event, "id" in event ? names.get(event.id) : undefined);
      }
      update((e) => finish(e, "error", "The connection closed before the answer was complete."));
    } catch (error) {
      if (abort.signal.aborted) update((e) => finish(e, "stopped"));
      else update((e) => finish(e, "error", error instanceof Error ? error.message : "The request failed."));
    } finally {
      if (controller.current === abort) {
        controller.current = null;
        setRunning(null);
      }
      ended.current();
      // A change already under way finishes on the server after Stop, so look again shortly.
      if (abort.signal.aborted) setTimeout(() => ended.current(), 3000);
    }
  }, []);

  const stop = useCallback(() => controller.current?.abort(), []);
  const clear = useCallback(() => {
    controller.current?.abort();
    sessions.current = {};
    setChats({});
  }, []);

  /** Start one conversation again. The others stay. */
  const restart = useCallback((key: string) => {
    delete sessions.current[key];
    setChats(({ [key]: _, ...others }) => others);
  }, []);

  return { chats, running, send, stop, clear, restart };
}
