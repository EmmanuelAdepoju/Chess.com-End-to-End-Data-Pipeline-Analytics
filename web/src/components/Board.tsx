import { useEffect, useState } from "react";

// The 8x8 mark from the landing design. Static, or (loading) a knight touring
// the board with a fading trail.

const LANDING_LIT = [10, 21, 27, 36, 45, 52];
const TRAIL = 7;

/** A full knight's tour from a1 (Warnsdorff's rule: go where the fewest onward moves are). */
function knightsTour(): number[] {
  const jumps = [[1, 2], [2, 1], [2, -1], [1, -2], [-1, -2], [-2, -1], [-2, 1], [-1, 2]];
  const seen = new Set<number>();
  const next = (sq: number) =>
    jumps
      .map(([dr, dc]) => [Math.floor(sq / 8) + dr, (sq % 8) + dc])
      .filter(([r, c]) => r >= 0 && r < 8 && c >= 0 && c < 8)
      .map(([r, c]) => r * 8 + c)
      .filter((s) => !seen.has(s));
  const path = [56];
  seen.add(56);
  while (path.length < 64) {
    const options = next(path[path.length - 1]);
    if (options.length === 0) break;
    const best = options.reduce((a, b) => (next(b).length < next(a).length ? b : a));
    path.push(best);
    seen.add(best);
  }
  return path;
}

const TOUR = knightsTour();

function useTourStep(active: boolean): number {
  const [step, setStep] = useState(0);
  useEffect(() => {
    if (!active || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const id = window.setInterval(() => setStep((s) => s + 1), 160);
    return () => window.clearInterval(id);
  }, [active]);
  return step;
}

export function Board({ size = 104, touring = false }: { size?: number; touring?: boolean }) {
  const step = useTourStep(touring);
  const glow = new Map<number, number>(); // square -> opacity
  if (touring) {
    for (let i = 0; i < TRAIL; i++) glow.set(TOUR[(step - i + 64 * 8) % TOUR.length], 1 - i / TRAIL);
  } else {
    LANDING_LIT.forEach((sq) => glow.set(sq, 1));
  }
  return (
    <div className="board" style={{ width: size, height: size }} aria-hidden="true">
      {Array.from({ length: 64 }, (_, i) => {
        const dark = (Math.floor(i / 8) + i) % 2 === 1;
        const lit = glow.get(i);
        return (
          <div key={i} className={dark ? "sq dark" : "sq"}>
            {lit !== undefined && <div className="sq-lit" style={{ opacity: lit }} />}
          </div>
        );
      })}
    </div>
  );
}
