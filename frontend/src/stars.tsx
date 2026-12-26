import { useCallback, useState } from "react";

interface Star {
  id: number;
  x: number;
  y: number;
  dx: number;
  dy: number;
  turn: number;
  size: number;
  delay: number;
  shape: string;
}

const SHAPES = ["⭐", "⭐", "🌟", "✨", "💚"];
const LIFE_MS = 1600;
let made = 0;

const between = (low: number, high: number) => low + Math.random() * (high - low);

function scatter(x: number, y: number, count: number, reach: number, delay: number): Star[] {
  return Array.from({ length: count }, (_, n) => {
    const angle = (n / count) * Math.PI * 2 + between(-0.2, 0.2);
    const distance = between(reach * 0.45, reach);
    return {
      id: ++made,
      x,
      y,
      dx: Math.cos(angle) * distance,
      dy: Math.sin(angle) * distance - reach * 0.25,
      turn: between(-240, 240),
      size: between(1.6, 3.6),
      delay,
      shape: SHAPES[n % SHAPES.length]!,
    };
  });
}

/** 누른 자리에서 별이 튀어나온다. */
export function useStars() {
  const [stars, setStars] = useState<Star[]>([]);
  const add = useCallback((fresh: Star[]) => {
    setStars((now) => [...now, ...fresh]);
    const gone = new Set(fresh.map((star) => star.id));
    const last = Math.max(...fresh.map((star) => star.delay));
    setTimeout(() => setStars((now) => now.filter((star) => !gone.has(star.id))), LIFE_MS + last);
  }, []);
  const burst = useCallback(
    (from: Element, count = 22) => {
      const { left, top, width, height } = from.getBoundingClientRect();
      add(scatter(left + width / 2, top + height / 2, count, 60 + count * 10, 0));
    },
    [add],
  );
  const shower = useCallback(
    () =>
      add(
        Array.from({ length: 6 }, (_, n) =>
          scatter(innerWidth * between(0.12, 0.88), innerHeight * between(0.2, 0.7), 14, 240, n * 220),
        ).flat(),
      ),
    [add],
  );
  const sky = (
    <div aria-hidden className="pointer-events-none fixed inset-0 z-50 overflow-hidden">
      {stars.map((star) => (
        <span
          key={star.id}
          className="star absolute leading-none"
          style={
            {
              left: star.x,
              top: star.y,
              fontSize: `${star.size}rem`,
              animationDelay: `${star.delay}ms`,
              "--dx": `${star.dx}px`,
              "--dy": `${star.dy}px`,
              "--turn": `${star.turn}deg`,
            } as React.CSSProperties
          }
        >
          {star.shape}
        </span>
      ))}
    </div>
  );
  return { sky, burst, shower };
}
