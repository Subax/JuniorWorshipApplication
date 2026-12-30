import { useEffect, useState } from "react";
import { type Church, type Me, type Student, get } from "./api";
import { Icon, type IconName } from "./icons";
import { readKept, writeKept } from "./kept";
import { menusFor, pagesFor } from "./menu";

type Kind = "children" | "wiki" | "discussions" | "events";
interface Seen {
  kind: Kind;
  id: number;
}
interface Titled {
  id: number;
  title: string;
}

const SHOWN = 3;
/** 지워졌거나 더는 열 수 없는 문서가 있어도 세 개를 채우도록 조금 더 기억한다. */
const REMEMBERED = 6;

/** 문서의 이름은 기기에 남기지 않고, 볼 수 있는 목록을 서버에서 읽어 찾는다. */
const KINDS: Record<Kind, { icon: IconName; read: () => Promise<Titled[]> }> = {
  children: {
    icon: "file-text",
    read: async () => (await get<Student[]>("/students")).map(({ id, name }) => ({ id, title: name })),
  },
  wiki: {
    icon: "library",
    read: async () => (await get<{ contents: { pages: Titled[] }[] }>("/wiki")).contents.flatMap(({ pages }) => pages),
  },
  discussions: {
    icon: "lightbulb",
    read: async () => (await get<{ id: number; question: string }[]>("/discussions")).map(({ id, question }) => ({ id, title: question })),
  },
  events: {
    icon: "tent",
    read: async () => (await get<{ events: { id: number; name: string }[] }>("/events")).events.map(({ id, name }) => ({ id, title: name })),
  },
};

const seenAt = ([kind = "", id = ""]: string[]): Seen | null =>
  kind in KINDS && /^\d+$/.test(id) ? { kind: kind as Kind, id: Number(id) } : null;
/** 접어 둔 것은 이 기기에 선생님마다 기억한다. */
const foldedKey = (me: Me) => `recent-folded-${me.id}`;
const same = (one: Seen, other: Seen) => one.kind === other.kind && one.id === other.id;

/** 왼쪽 메뉴의 '최근에 본 것'. 접어 두면 문서의 이름을 읽지 않는다. */
export function Recent({ me, church, path }: { me: Me; church: Church; path: string[] }) {
  const [list, setList] = useState(() => readKept<Seen>("recent", me.id));
  const [titles, setTitles] = useState<Partial<Record<Kind, Titled[]>>>({});
  const [folded, setFolded] = useState(() => localStorage.getItem(foldedKey(me)) !== null);
  const fold = () => {
    if (folded) localStorage.removeItem(foldedKey(me));
    else localStorage.setItem(foldedKey(me), "1");
    setFolded(!folded);
  };
  const now = seenAt(path);
  const at = now && `${now.kind}/${now.id}`;
  useEffect(() => {
    if (!now) return;
    const next = [now, ...list.filter((each) => !same(each, now))].slice(0, REMEMBERED);
    writeKept("recent", me.id, next);
    setList(next);
  }, [at, me.id]);

  // 꺼진 기능이나 맡지 않은 일의 문서는 나오지 않는다.
  const routes = new Set(menusFor(me, church).flatMap((menu) => pagesFor(menu, me, church).map((page) => page.route)));
  const open = list.filter((each) => routes.has(each.kind));
  // 처음 열 때와, 읽어 둔 목록에 없는 새 문서를 열었을 때만 다시 읽는다.
  const unknown = [...new Set(open.filter((each) => !titles[each.kind]?.some(({ id }) => id === each.id)).map((each) => each.kind))].sort().join();
  useEffect(() => {
    if (folded) return;
    let here = true;
    for (const kind of unknown.split(",").filter(Boolean) as Kind[])
      KINDS[kind].read().then(
        (found) => here && setTitles((before) => ({ ...before, [kind]: found })),
        () => undefined,
      );
    return () => {
      here = false;
    };
  }, [unknown, at, folded]);

  const shown = open.flatMap((each) => {
    const title = titles[each.kind]?.find(({ id }) => id === each.id)?.title;
    return title ? [{ ...each, title }] : [];
  }).slice(0, SHOWN);
  // 이름을 읽는 동안에도 제목은 그대로 두고, 읽었는데 보여 줄 문서가 없을 때만 모두 숨긴다.
  if (open.length === 0 || (!folded && shown.length === 0 && open.every((each) => titles[each.kind]))) return null;
  return (
    <nav aria-labelledby="recent" className="mt-1 space-y-0.5 rail:hidden">
      <h2>
        <button
          type="button"
          id="recent"
          aria-expanded={!folded}
          className="press flex min-h-11 w-full items-center justify-between rounded-xl px-3 text-base font-medium text-soft hover:bg-white/60"
          onClick={fold}
        >
          최근에 본 것
          <Icon name="chevron-right" className={`size-4.5 transition-transform ${folded ? "" : "rotate-90"}`} />
        </button>
      </h2>
      {!folded &&
        shown.map(({ kind, id, title }) => (
          <a
            key={`${kind}/${id}`}
            href={`#/${kind}/${id}`}
            aria-current={at === `${kind}/${id}` ? "page" : undefined}
            className="press flex min-h-11 items-center gap-3 rounded-xl px-3 hover:bg-white/60 aria-[current]:font-semibold"
          >
            <Icon name={KINDS[kind].icon} className="size-5 text-soft" />
            <span className="min-w-0 truncate">{title}</span>
          </a>
        ))}
    </nav>
  );
}
