import { Badge } from "../components/ui";
import { resultLabel, shortDate, storyTime } from "../format";
import type { EvidenceEvent } from "../types";

export function Evidence({ events, name }: { events: EvidenceEvent[]; name: string }) {
  return (
    <section className="min-w-0 flex-1 overflow-y-auto p-8">
      <h1 className="text-2xl font-semibold text-navy">Activity log</h1>
      <p className="mt-1 text-muted">Everything that was checked, decided and changed for {name}, newest first.</p>
      {events.length ? (
        <div className="mt-6 overflow-x-auto rounded-lg border border-line bg-white">
          <table className="w-full text-left text-sm">
            <thead className="text-muted">
              <tr>
                {["Time", "By", "What happened", "Result", "Rule", "Reference"].map((heading) => (
                  <th key={heading} className="px-4 py-2.5 font-medium">
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {[...events].reverse().map((event) => {
                const [label, tone] = resultLabel(event.outcome);
                return (
                  <tr key={event.id} className="border-t border-line align-top">
                    <td className="px-4 py-2.5 whitespace-nowrap">
                      {shortDate(event.at)}, {storyTime(event.at)}
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap">{event.actor}</td>
                    <td className="px-4 py-2.5">
                      <span className="font-medium">{event.title}</span>
                      <span className="block text-muted">{event.detail}</span>
                    </td>
                    <td className="px-4 py-2.5">
                      <Badge tone={tone}>{label}</Badge>
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap">{event.rule}</td>
                    <td className="px-4 py-2.5 whitespace-nowrap">{event.reference}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="mt-6 text-muted">Nothing recorded yet.</p>
      )}
    </section>
  );
}
