import { useEffect, useState } from "react";
import { useSmoothText } from "../hooks/useSmoothText";
import type { Source } from "../types";
import { RichText, withoutHalfMarkup } from "./RichText";

interface Props {
  text: string;
  sources: Source[];
  live: boolean; // the exchange is still running
  onSource: (source: Source) => void;
  onSettled?: (settled: boolean) => void;
}

export function StreamedText({ text, sources, live, onSource, onSettled }: Props) {
  // Decided once: an answer that was already finished, such as after switching screens, is not replayed.
  const [animate] = useState(live);
  const { shown, settled } = useSmoothText(text, animate);
  useEffect(() => onSettled?.(settled), [settled, onSettled]);
  return (
    <RichText text={settled ? text : withoutHalfMarkup(shown)} sources={sources} onSource={onSource} caret={!settled} />
  );
}
