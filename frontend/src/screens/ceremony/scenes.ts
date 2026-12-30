/** 시상식의 순서와 두 가지 영상. 이름은 영상에 넣지 않고 이 기기의 화면에서만 겹친다. */
export interface Prize {
  id: string;
  name: string;
  note: string;
  emoji: string;
  names: string[];
}

export type Scene =
  | { kind: "title" }
  | { kind: "prize"; prize: Prize }
  | { kind: "names"; prize: Prize; names: string[]; page: number; pages: number }
  | { kind: "end" };

const AT_ONCE = 12;

/** 여는 화면, 상마다 상 이름과 받는 친구들, 마무리. 한 화면에는 이름을 12명까지 넣는다. */
export function scenesOf(prizes: Prize[]): Scene[] {
  const middle = prizes.flatMap((prize): Scene[] => {
    const pages = Math.ceil(prize.names.length / AT_ONCE);
    const each = Math.ceil(prize.names.length / pages);
    return [
      { kind: "prize", prize },
      ...Array.from({ length: pages }, (_, page) => ({
        kind: "names" as const,
        prize,
        names: prize.names.slice(page * each, (page + 1) * each),
        page: page + 1,
        pages,
      })),
    ];
  });
  return [{ kind: "title" }, ...middle, { kind: "end" }];
}

export type Clip = "open" | "stage" | "prize" | "end";
export type Style = "movie" | "friends";

export const STYLES: Record<Style, { name: string; note: string; clips: Record<Clip, string>; rest: Clip }> = {
  movie: {
    name: "영화",
    note: "구름 위의 문이 열리는 웅장한 영상",
    clips: { open: "movie-open", stage: "movie-stage", prize: "movie-trophy", end: "movie-end" },
    rest: "end",
  },
  friends: {
    name: "캐릭터",
    note: "새싹이와 양이 함께 춤추는 귀여운 영상",
    clips: { open: "friends-open", stage: "friends-stage", prize: "friends-stage", end: "friends-end" },
    // 마지막 인사 뒤에도 계속 춤춘다.
    rest: "stage",
  },
};

export const posterOf = (file: string) => `/ceremony/${file}.jpg`;

/** 긴 이름은 띄어쓰기에서 두 줄로 나눈다. */
function halves(name: string): string[] {
  const words = name.split(" ");
  if (words.length < 2 || name.length < 8) return [name];
  const cuts = words.slice(1).map((_, i) => [words.slice(0, i + 1).join(" "), words.slice(i + 1).join(" ")]);
  return cuts.reduce((best, cut) => (Math.max(...cut.map((s) => s.length)) < Math.max(...best.map((s) => s.length)) ? cut : best));
}

export interface Layout {
  columns: number;
  size: number;
  lines: string[][];
}

/** 이름 전체가 가장 크게 보이는 칸 수와 글자 크기. measure는 글자 크기를 1로 봤을 때의 너비. */
export function layoutOf(names: string[], box: { width: number; height: number }, largest: number, pad: number, measure: (text: string) => number): Layout {
  const ways = [names.map((name) => [name]), names.map(halves)];
  let best: Layout = { columns: 1, size: 0, lines: ways[0]! };
  for (const lines of ways) {
    const rows = Math.max(...lines.map((each) => each.length));
    const widest = Math.max(...lines.flat().map(measure));
    for (let columns = 1; columns <= Math.min(names.length, 6); columns++) {
      const down = Math.ceil(names.length / columns);
      const size = Math.min(largest, box.width / columns / (widest + pad), box.height / down / (rows * 1.16 + 0.42));
      // 같은 크기라면 빈칸이 적은 쪽을 고른다.
      const empty = (columns * down - names.length) / 100;
      const old = (best.columns * Math.ceil(names.length / best.columns) - names.length) / 100;
      if (size * (1 - empty) > best.size * (1 - old) + 0.01) best = { columns, size, lines };
    }
  }
  return best;
}

interface Taste {
  style: Style;
  sound: boolean;
}
const KEY = "ceremony";

/** 지난번에 고른 영상과 소리. 이 기기에만 남는다. */
export function readTaste(): Taste {
  const saved = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<Taste>;
  return { style: saved.style === "friends" ? "friends" : "movie", sound: saved.sound !== false };
}
export const keepTaste = (taste: Taste) => localStorage.setItem(KEY, JSON.stringify(taste));
