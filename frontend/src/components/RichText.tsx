import { CirclePlay } from "lucide-react";
import type { ReactNode } from "react";
import { courseLink, linkedCourse } from "../courses";
import { clock } from "../format";
import type { Source } from "../types";

const TOKENS = /(\*\*[^*]+\*\*|\*[^*\s](?:[^*]*[^*\s])?\*|`[^`]+`|\[[^\[\]]*§[^\[\]]*\]|\[[^\[\]§]+\]\([^()\s]*\))/g;
const LINK = /^\[([^\[\]§]+)\]\(([^()\s]*)\)$/;

/** Read a bracket such as "Guide § 2.1, § 2.3". A title carries over when a later part leaves it out. */
function citations(bracket: string): string[] {
  let title = "";
  return [...bracket.slice(1, -1).matchAll(/(?:\band\s+(?=§))?([^§;,]*)§\s*(\d+(?:\.\d+)*)?/g)].map((match) => {
    title = match[1].trim() || title;
    return `${title} § ${match[2] ?? ""}`.trim();
  });
}

/** Hide markup that has only half arrived, so a reader never sees it flicker. */
export function withoutHalfMarkup(text: string): string {
  const complete = text.replace(/\[[^\]]*$|\[[^\]§]*\](?:\([^)]*)?$/, "");
  const openBold = complete.split("**").length % 2 === 0 ? complete.lastIndexOf("**") : -1;
  return openBold < 0 ? complete : complete.slice(0, openBold) + complete.slice(openBold + 2);
}

interface Props {
  text: string;
  sources: Source[];
  onSource: (source: Source) => void;
  caret?: boolean;
}

/** Shows the model's text as React elements. It never inserts HTML. */
export function RichText({ text, sources, onSource, caret = false }: Props) {
  const inline = (line: string): ReactNode[] =>
    line.split(TOKENS).map((part, i) => {
      if (/^\*\*[^*]+\*\*$/.test(part)) return <strong key={i}>{part.slice(2, -2)}</strong>;
      if (/^\*[^*]+\*$/.test(part)) return <em key={i}>{part.slice(1, -1)}</em>;
      if (/^`[^`]+`$/.test(part)) return <code key={i} className="font-mono text-[13px]">{part.slice(1, -1)}</code>;
      const link = LINK.exec(part);
      if (link) {
        // Only links to our own course pages work. Any other address is shown as plain words.
        const place = linkedCourse(link[2]);
        if (!place) return link[1];
        return (
          <a key={i} href={courseLink(place.course, place.start)} className="font-medium text-info underline-offset-2 hover:underline">
            <CirclePlay size={15} aria-hidden="true" className="mr-1 inline-block align-[-2px]" />
            {link[1]}
          </a>
        );
      }
      if (part.startsWith("[") && part.includes("§")) {
        return citations(part).map((name, j) => {
          const source = sources.find((s) => s.verified && s.citation.toLowerCase() === name.toLowerCase());
          const style = "mx-0.5 inline-block rounded border px-1.5 text-[13px] leading-5 whitespace-nowrap";
          const place = source?.video_url ? linkedCourse(source.video_url) : undefined;
          if (place) {
            return (
              <a
                key={`${i}-${j}`}
                href={courseLink(place.course, place.start)}
                aria-label={`${place.course.title} video at ${clock(place.start ?? 0)}`}
                className={`${style} border-info/25 bg-info-tint text-info hover:border-info`}
              >
                <CirclePlay size={13} aria-hidden="true" className="mr-1 inline-block align-[-2px]" />
                {place.course.title} {clock(place.start ?? 0)}
              </a>
            );
          }
          return source ? (
            <button
              key={`${i}-${j}`}
              type="button"
              className={`${style} border-info/25 bg-info-tint text-info hover:border-info`}
              onClick={() => onSource(source)}
            >
              {name}
            </button>
          ) : (
            <span key={`${i}-${j}`} data-unlinked className={`${style} border-line text-muted`}>
              {name}
            </span>
          );
        });
      }
      return part;
    });

  type Block = { list: boolean; lines: string[] };
  const blocks: Block[] = [];
  for (const line of text.split("\n")) {
    const bullet = /^\s*(?:[-*•]|\d+\.)\s+(.*)$/.exec(line);
    const previous = blocks.at(-1);
    if (bullet && previous?.list) previous.lines.push(bullet[1]);
    else if (bullet) blocks.push({ list: true, lines: [bullet[1]] });
    else if (line.trim()) blocks.push({ list: false, lines: [line] });
  }
  const mark = <span aria-hidden="true" className="ml-0.5 inline-block h-4 w-0.5 animate-caret bg-navy align-text-bottom" />;
  return (
    <div className="space-y-2.5">
      {blocks.map((block, b) => {
        const lastBlock = caret && b === blocks.length - 1;
        return block.list ? (
          <ul key={b} className="list-disc space-y-1 pl-5 marker:text-muted">
            {block.lines.map((line, i) => (
              <li key={i}>
                {inline(line)}
                {lastBlock && i === block.lines.length - 1 && mark}
              </li>
            ))}
          </ul>
        ) : (
          <p key={b}>
            {inline(block.lines[0])}
            {lastBlock && mark}
          </p>
        );
      })}
    </div>
  );
}
