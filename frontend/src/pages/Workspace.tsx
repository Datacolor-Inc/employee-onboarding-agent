import { useEffect, useState } from "react";
import { assistantFor } from "../assistants";
import { BrandLoader } from "../components/BrandLoader";
import { Conversation } from "../components/Conversation";
import { Records } from "../components/Records";
import { Sidebar, type Page } from "../components/Sidebar";
import { Notice } from "../components/ui";
import { chatKey, useChat } from "../hooks/useChat";
import { useCourseRoute } from "../hooks/useCourseRoute";
import { useOnboarding } from "../hooks/useOnboarding";
import { onAnnouncement } from "../lib";
import { CoursePage } from "./CoursePage";
import { Evidence } from "./Evidence";

export function Workspace() {
  const [page, setPage] = useState<Page>("new_hire");
  const [checked, setChecked] = useState<Record<string, boolean>>({});
  const { employeeId, setEmployeeId, hires, snapshot, events, problem, refresh } = useOnboarding("H-10482");

  const { place, close } = useCourseRoute();

  const chat = useChat(
    (event, tool) => {
      if (event.type !== "tool_finished") return;
      if (tool?.name === "get_access" && tool.employeeId === employeeId) {
        void refresh().then(() => setChecked((all) => ({ ...all, [employeeId]: true })));
      } else if (event.status === "changed") {
        void refresh();
      }
    },
    () => void refresh(),
  );

  const { clear } = chat;
  useEffect(
    () =>
      onAnnouncement((message) => {
        if (message === "reset") clear();
        setChecked({});
        void refresh();
      }),
    [clear, refresh],
  );

  const view = page === "evidence" ? null : page;
  const key = view && chatKey(view, employeeId);
  // The list has the name at once, so the welcome never flashes without it.
  const hire = snapshot?.hire ?? hires.find((h) => h.employee_id === employeeId) ?? null;

  return (
    <div className="flex h-full">
      <Sidebar
        page={page}
        onPage={(next) => {
          close();
          setPage(next);
        }}
        hires={hires}
        employeeId={employeeId}
        onEmployee={(id) => {
          close();
          setEmployeeId(id);
        }}
      />
      <main className="flex min-w-0 flex-1 flex-col">
        {problem && (
          <div className="p-4 pb-0">
            <Notice tone="bad">{problem}</Notice>
          </div>
        )}
        <div className="flex min-h-0 flex-1">
          {view && key ? (
            <>
              {place ? (
                <CoursePage place={place} assigned={snapshot?.courses ?? []} mine={view === "new_hire"} onBack={close} />
              ) : (
                <Conversation
                  key={key}
                  assistant={assistantFor(view, hire)}
                  exchanges={chat.chats[key] ?? []}
                  running={chat.running === key}
                  blocked={chat.running !== null && chat.running !== key}
                  onSend={(question) => void chat.send(view, employeeId, question)}
                  onStop={chat.stop}
                  onRestart={() => chat.restart(key)}
                />
              )}
              <aside aria-label="Records" className="w-[23rem] shrink-0 space-y-3 overflow-y-auto border-l border-line p-4 max-lg:hidden">
                {snapshot ? (
                  <Records view={view} snapshot={snapshot} checked={!!checked[employeeId]} />
                ) : (
                  <div className="grid h-40 place-items-center">
                    <BrandLoader size={40} />
                  </div>
                )}
              </aside>
            </>
          ) : (
            <Evidence events={events} name={hire?.name ?? employeeId} />
          )}
        </div>
      </main>
    </div>
  );
}
