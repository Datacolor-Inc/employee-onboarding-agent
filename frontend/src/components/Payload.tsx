import { Check, Copy } from "lucide-react";
import { useState, type ReactNode } from "react";
import { cx } from "../lib";

type Json = unknown;
const isObject = (value: Json): value is Record<string, Json> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const readable = (key: string) => key.replaceAll("_", " ").replace(/^\w/, (c) => c.toUpperCase());

/** Shows a value the way a person would lay it out: fields, lists and small tables. */
function Value({ value }: { value: Json }): ReactNode {
  if (value === null || value === undefined || value === "") return <span className="text-muted">None</span>;
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) {
    if (!value.length) return <span className="text-muted">None</span>;
    if (value.every(isObject)) {
      const rows = value as Record<string, Json>[];
      const columns = [...new Set(rows.flatMap((row) => Object.keys(row)))];
      const isFlat = columns.length <= 5 && rows.every((row) => columns.every((c) => String(row[c] ?? "").length < 60));
      if (!isFlat) {
        return (
          <ul className="space-y-2">
            {rows.map((row, i) => (
              <li key={i} className="border-l-2 border-line pl-3">
                <Fields data={row} />
              </li>
            ))}
          </ul>
        );
      }
      return (
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead>
              <tr>
                {columns.map((c) => (
                  <th key={c} className="py-1 pr-4 font-normal whitespace-nowrap text-muted">
                    {readable(c)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={i} className="border-t border-line">
                  {columns.map((c) => (
                    <td key={c} className="py-1 pr-4 align-top">
                      <Value value={row[c]} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }
    return value.map((item) => (Array.isArray(item) ? item.join(" + ") : String(item))).join(", ");
  }
  if (isObject(value)) return <Fields data={value} />;
  return <span className="break-words whitespace-pre-line">{String(value)}</span>;
}

function Fields({ data }: { data: Record<string, Json> }) {
  return (
    <dl className="space-y-1">
      {Object.entries(data).map(([key, value]) => {
        const nested = isObject(value) || (Array.isArray(value) && value.some(isObject));
        return (
          <div key={key} className={nested ? "space-y-1" : "grid grid-cols-[9rem_minmax(0,1fr)] gap-3"}>
            <dt className="text-muted">{readable(key)}</dt>
            <dd className={cx("min-w-0", nested && "border-l-2 border-line pl-3")}>
              <Value value={value} />
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

const JSON_TOKENS = /("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?)/g;

function JsonCode({ data }: { data: Json }) {
  const text = JSON.stringify(data, null, 2);
  const out: ReactNode[] = [];
  let at = 0;
  for (const match of text.matchAll(JSON_TOKENS)) {
    out.push(text.slice(at, match.index));
    const color = match[2] ? "text-info" : match[1] ? "text-good" : "text-warn";
    out.push(
      <span key={match.index} className={color}>
        {match[1] ?? match[0]}
      </span>,
      match[2] ?? "",
    );
    at = match.index + match[0].length;
  }
  out.push(text.slice(at));
  return (
    <pre className="max-h-72 overflow-auto rounded-md bg-canvas p-3 font-mono text-xs leading-5 whitespace-pre-wrap">
      {out}
    </pre>
  );
}

export function Payload({ request, response }: { request: Record<string, Json>; response?: Record<string, Json> }) {
  const [raw, setRaw] = useState(false);
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    await navigator.clipboard.writeText(JSON.stringify({ request, response }, null, 2));
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  const sections: [string, Record<string, Json> | undefined][] = [
    ["Request", request],
    ["Response", response],
  ];
  return (
    <div className="mt-2 mb-1 rounded-md border border-line bg-white text-[13px]">
      <div className="flex items-center gap-1 border-b border-line px-2 py-1">
        {["Details", "JSON"].map((name, i) => (
          <button
            key={name}
            type="button"
            aria-pressed={raw === (i === 1)}
            onClick={() => setRaw(i === 1)}
            className={cx("rounded px-2 py-0.5", raw === (i === 1) ? "bg-tint font-medium text-navy" : "text-muted hover:text-navy")}
          >
            {name}
          </button>
        ))}
        <button
          type="button"
          onClick={() => void copy()}
          className="ml-auto flex items-center gap-1 rounded px-2 py-0.5 text-muted hover:text-navy"
        >
          {copied ? <Check size={13} /> : <Copy size={13} />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <div className="space-y-3 p-3">
        {sections.map(
          ([name, data]) =>
            data && (
              <div key={name}>
                <h4 className="mb-1 font-semibold text-navy">{name}</h4>
                {raw ? <JsonCode data={data} /> : <Fields data={data} />}
              </div>
            ),
        )}
      </div>
    </div>
  );
}
