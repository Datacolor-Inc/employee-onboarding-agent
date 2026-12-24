import { RotateCcw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Assistant } from "../assistants";
import type { Exchange } from "../chat";
import type { Source } from "../types";
import { Composer } from "./Composer";
import { ExchangeView } from "./ExchangeView";
import { SourceSheet } from "./SourceSheet";
import { Button } from "./ui";
import { Welcome } from "./Welcome";

interface Props {
  assistant: Assistant;
  exchanges: Exchange[];
  running: boolean;
  blocked: boolean;
  onSend: (question: string) => void;
  onStop: () => void;
  onRestart: () => void;
}

export function Conversation({ assistant, exchanges, running, blocked, onSend, onStop, onRestart }: Props) {
  const [source, setSource] = useState<Source | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const started = exchanges.length > 0;

  useEffect(() => {
    // Text grows letter by letter, so follow its height and not the messages. Stop when the reader scrolls up.
    const observer = new ResizeObserver(() => {
      if (follow.current && scroller.current) scroller.current.scrollTop = scroller.current.scrollHeight;
    });
    if (content.current) observer.observe(content.current);
    return () => observer.disconnect();
  }, []);

  const send = (question: string) => {
    follow.current = true;
    onSend(question);
  };

  return (
    <section aria-label="Conversation" className="flex min-h-0 min-w-0 flex-1 flex-col">
      {started && (
        <header className="flex h-12 shrink-0 items-center justify-end border-b border-line px-4">
          <Button variant="ghost" disabled={running} onClick={onRestart}>
            <RotateCcw size={15} />
            New conversation
          </Button>
        </header>
      )}
      <div
        ref={scroller}
        className="min-h-0 flex-1 overflow-y-auto px-6"
        onScroll={({ currentTarget: el }) => {
          follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
        }}
      >
        <div
          ref={content}
          className="mx-auto max-w-3xl space-y-8 py-6"
          onClickCapture={() => {
            follow.current = false; // opening a tool call must not jump the page to the bottom
          }}
        >
          {!started && <Welcome assistant={assistant} disabled={blocked} onAsk={send} />}
          {exchanges.map((exchange) => (
            <ExchangeView key={exchange.id} exchange={exchange} onSource={setSource} />
          ))}
        </div>
      </div>
      <div className="mx-auto w-full max-w-[51rem] px-6 pb-5">
        <Composer
          suggestions={started ? assistant.help.map((item) => item.question) : []}
          placeholder={assistant.placeholder}
          running={running}
          blocked={blocked}
          onSend={send}
          onStop={onStop}
        />
      </div>
      <SourceSheet source={source} onClose={() => setSource(null)} />
    </section>
  );
}
