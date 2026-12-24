/** The Datacolor dots, at the positions and colors of the logo mark. */
const DOTS = [
  { x: 630, y: 233, color: "#c20302", column: 0 },
  { x: 630, y: 677, color: "#c20302", column: 0 },
  { x: 630, y: 1121, color: "#c20302", column: 0 },
  { x: 630, y: 1565, color: "#c20302", column: 0 },
  { x: 917, y: 505, color: "#a6a6a6", column: 1 },
  { x: 917, y: 899, color: "#a6a6a6", column: 1 },
  { x: 917, y: 1334, color: "#a6a6a6", column: 1 },
  { x: 1161, y: 677, color: "#fcbc00", column: 2 },
  { x: 1161, y: 1121, color: "#fcbc00", column: 2 },
  { x: 1421, y: 899, color: "#008234", column: 3 },
];

export function BrandLoader({ size = 24 }: { size?: number }) {
  return (
    <svg viewBox="480 80 1240 1640" height={size} width={(size * 1240) / 1640} aria-hidden="true" className="shrink-0">
      {DOTS.map(({ x, y, color, column }) => (
        <circle
          key={`${x}-${y}`}
          cx={x}
          cy={y}
          r={100}
          fill={color}
          className="animate-flow"
          style={{ animationDelay: `${column * 0.14}s` }}
        />
      ))}
    </svg>
  );
}
