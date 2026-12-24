import { useCallback, useEffect, useRef, useState } from "react";

const PIXELS = [
  "......k......",
  ".....krk.....",
  ".....krk.k...",
  "....krrkkrk..",
  "..k.krorkrk..",
  ".krkrroorrk..",
  ".krrroooorrk.",
  "krrrooyoorrk.",
  "krrooyyyoorrk",
  "krrooyyyyorrk",
  "krroyywyyoork",
  "krroyywwyyork",
  ".krooywwyyok.",
  ".kkrooyyyokk.",
  "...kkkkkkkk..",
];
const FILL: Record<string, string> = {
  k: "var(--nb-black)", r: "var(--nb-red)", o: "var(--nb-orange)", y: "var(--nb-yellow)", w: "#fff",
};

/** Flickers briefly on load and again when pressed. Still when reduced motion is on. */
export function Flame() {
  const [flipped, setFlipped] = useState(false);
  const timer = useRef<number>(undefined);

  const flicker = useCallback(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    clearInterval(timer.current);
    let left = 8;
    timer.current = window.setInterval(() => {
      setFlipped((f) => !f);
      if (--left === 0) clearInterval(timer.current);
    }, 160);
  }, []);

  useEffect(() => {
    flicker();
    return () => clearInterval(timer.current);
  }, [flicker]);

  return (
    <button type="button" className="flame" aria-label="Stoke the flame" onClick={flicker}>
      <svg viewBox="0 0 13 15" shapeRendering="crispEdges" aria-hidden="true">
        <g transform={flipped ? "translate(13 0) scale(-1 1)" : undefined}>
          {PIXELS.flatMap((row, y) =>
            [...row].map((c, x) => c !== "." && <rect key={`${x}-${y}`} x={x} y={y} width="1.02" height="1.02" fill={FILL[c]} />),
          )}
        </g>
      </svg>
    </button>
  );
}
