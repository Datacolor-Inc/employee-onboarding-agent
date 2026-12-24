import type { Assistant } from "../assistants";

interface Props {
  assistant: Assistant;
  disabled: boolean;
  onAsk: (question: string) => void;
}

export function Welcome({ assistant, disabled, onAsk }: Props) {
  return (
    <div className="pt-[9vh]">
      <h1 className="text-[28px] leading-tight font-semibold text-navy">{assistant.title}</h1>
      <p className="mt-3 max-w-[60ch] text-base text-muted">{assistant.intro}</p>
      <ul aria-label="What I can help with" className="mt-8 grid gap-3 sm:grid-cols-2">
        {assistant.help.map(({ icon: Icon, title, text, question }) => (
          <li key={title}>
            <button
              type="button"
              disabled={disabled}
              onClick={() => onAsk(question)}
              className="flex h-full w-full gap-3.5 rounded-lg border border-line bg-white p-4 text-left transition-colors hover:border-info hover:bg-info-tint/40 disabled:opacity-50"
            >
              <Icon size={20} className="mt-0.5 shrink-0 text-info" />
              <span>
                <span className="block font-semibold text-navy">{title}</span>
                <span className="mt-1 block text-sm text-muted">{text}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
