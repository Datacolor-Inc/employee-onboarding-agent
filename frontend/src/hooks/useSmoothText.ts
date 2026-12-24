import { useEffect, useRef, useState } from "react";

const BASE_SPEED = 110; // characters a second
const CATCH_UP = 0.9; // share of the backlog added to the speed

/**
 * Reveals text letter by letter. The model sends text in large pieces, so this evens them out.
 * It speeds up when it falls behind, so the display never trails far behind the model.
 */
export function useSmoothText(text: string, animate: boolean): { shown: string; settled: boolean } {
  const [length, setLength] = useState(animate ? 0 : text.length);
  const target = useRef(text.length);
  target.current = text.length;
  const settled = length >= text.length;

  useEffect(() => {
    if (settled) return;
    let frame = 0;
    let last = performance.now();
    let position = length;
    const tick = (now: number) => {
      const elapsed = Math.min(now - last, 100) / 1000;
      last = now;
      position += elapsed * (BASE_SPEED + (target.current - position) * CATCH_UP);
      setLength(Math.min(Math.floor(position), target.current));
      if (position < target.current) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
    // Restart only when there is new text to show after having caught up.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settled]);

  return { shown: text.slice(0, length), settled };
}
