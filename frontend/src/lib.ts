/** Join class names, skipping empty ones. */
export const cx = (...names: (string | false | null | undefined)[]) => names.filter(Boolean).join(" ");

export const initials = (name: string) =>
  name
    .split(" ")
    .map((part) => part[0])
    .slice(0, 2)
    .join("");

/** Ticket comments hold a message, then a line of verified facts. */
export function splitComment(comment: string): { message: string; facts: string | null } {
  const [message, facts] = comment.replace(/^\[Onboarding agent\]\s*/, "").split(/\s*Verified: /);
  return { message, facts: facts ? facts[0].toUpperCase() + facts.slice(1) : null };
}

/** Tells the main screen, open in another tab, that the presenter changed something. */
export type DemoMessage = "changed" | "reset";
const CHANNEL = "onboarding-demo";

export function announce(message: DemoMessage) {
  const channel = new BroadcastChannel(CHANNEL);
  channel.postMessage(message);
  channel.close();
}

export function onAnnouncement(handler: (message: DemoMessage) => void): () => void {
  const channel = new BroadcastChannel(CHANNEL);
  channel.onmessage = (event: MessageEvent<DemoMessage>) => handler(event.data);
  return () => channel.close();
}
