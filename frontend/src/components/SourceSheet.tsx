import { X } from "lucide-react";
import { Dialog } from "radix-ui";
import { longDate } from "../format";
import type { Source } from "../types";

export function SourceSheet({ source, onClose }: { source: Source | null; onClose: () => void }) {
  return (
    <Dialog.Root open={source !== null} onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-navy/20" />
        <Dialog.Content className="fixed inset-y-0 right-0 w-[min(28rem,100vw)] animate-sheet overflow-y-auto border-l border-line bg-white p-6">
          {source && (
            <>
              <div className="flex items-start justify-between gap-4">
                <Dialog.Description className="text-sm text-muted">{source.citation}</Dialog.Description>
                <Dialog.Close aria-label="Close" className="rounded p-1 text-muted hover:bg-tint">
                  <X size={18} />
                </Dialog.Close>
              </div>
              <Dialog.Title className="mt-1 text-xl font-semibold text-navy">{source.heading}</Dialog.Title>
              <p className="mt-4 whitespace-pre-line">{source.text}</p>
              <dl className="mt-6 grid grid-cols-[6rem_1fr] gap-y-1 border-t border-line pt-4 text-sm">
                <dt className="text-muted">Owner</dt>
                <dd>{source.owner}</dd>
                <dt className="text-muted">Version</dt>
                <dd>{source.version}</dd>
                <dt className="text-muted">Effective</dt>
                <dd>{source.effective && longDate(source.effective)}</dd>
              </dl>
            </>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
