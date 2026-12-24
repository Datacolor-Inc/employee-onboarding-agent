import { ArrowUp, Square } from "lucide-react";
import { useState, type FormEvent, type KeyboardEvent } from "react";
import { Button } from "./ui";

interface Props {
  suggestions: string[]; // shown once a conversation has started
  placeholder: string;
  running: boolean; // this conversation is answering
  blocked: boolean; // another conversation is answering
  onSend: (question: string) => void;
  onStop: () => void;
}

export function Composer({ suggestions, placeholder, running, blocked, onSend, onStop }: Props) {
  const [draft, setDraft] = useState("");
  const busy = running || blocked;
  const send = (text: string) => {
    if (busy || !text.trim()) return;
    onSend(text.trim());
    setDraft("");
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    send(draft);
  };
  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap gap-2 empty:hidden">
        {suggestions.map((text) => (
          <Button key={text} disabled={busy} onClick={() => onSend(text)}>
            {text}
          </Button>
        ))}
      </div>
      <form
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          send(draft);
        }}
        className="flex items-end gap-2 rounded-lg border border-[#b9c3cf] bg-white p-2 focus-within:border-info"
      >
        <textarea
          aria-label="Ask a question"
          placeholder={blocked ? "Waiting for the other answer to finish" : placeholder}
          rows={1}
          maxLength={2000}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
          className="field-sizing-content max-h-40 min-h-8 flex-1 resize-none px-2 py-1 outline-none placeholder:text-muted"
        />
        {running ? (
          <Button aria-label="Stop" onClick={onStop} className="size-8 p-0!">
            <Square size={13} fill="currentColor" />
          </Button>
        ) : (
          <Button type="submit" variant="primary" aria-label="Send" disabled={busy || !draft.trim()} className="size-8 p-0!">
            <ArrowUp size={17} />
          </Button>
        )}
      </form>
    </div>
  );
}
