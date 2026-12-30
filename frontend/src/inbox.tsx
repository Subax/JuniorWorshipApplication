import { type ReactNode, createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { call, get } from "./api";
import { Icon, type IconName } from "./icons";
import { Button, ToastHost, messageOf, momentOf, todayInKorea, usePolling, useToast } from "./ui";

/** 선생님 개인의 알림 하나. 끝낸 일은 서버의 목록에서 자동으로 빠진다. */
interface Item {
  key: string;
  title: string;
  /** 관리자가 직접 쓴 내용. */
  text: string | null;
  /** 누르면 여는 화면. 읽기만 하는 알림에는 없다. */
  href: string | null;
  at: string | null;
  read: boolean;
}

interface Inbox {
  unread: number;
  refresh: () => void;
  open: () => void;
}
const Context = createContext<Inbox>({ unread: 0, refresh: () => undefined, open: () => undefined });
export const useInbox = () => useContext(Context);

const CHECK_MS = 60_000;
/** 알림이 여는 화면의 첫 마디로 그림을 고른다. */
const ICONS: Record<string, IconName> = {
  connections: "plug",
  updates: "refresh-cw",
  discussions: "lightbulb",
  drive: "folder",
  orders: "wallet",
  captions: "captions",
  events: "tent",
  wiki: "library",
  care: "heart-handshake",
  cover: "calendar-sync",
  sound: "audio-lines",
  worship: "calendar-days",
};
export const iconFor = (href: string): IconName => ICONS[href.split("/")[1] ?? ""] ?? "list-checks";

/** 알림을 읽어 두고, 어느 화면에서나 같은 창을 연다. at이 바뀌면(화면 이동) 다시 읽는다. */
export function InboxHost({ at, children }: { at: string; children: ReactNode }) {
  const [items, setItems] = useState<Item[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [opened, setOpened] = useState(false);
  const latest = useRef(0);
  const refresh = useCallback(async () => {
    const turn = ++latest.current;
    try {
      const found = await get<Item[]>("/inbox");
      if (turn !== latest.current) return;
      setItems(found);
      setProblem(null);
    } catch (error) {
      if (turn === latest.current) setProblem(messageOf(error));
    }
  }, []);
  useEffect(() => {
    // 뒤로 가기로 화면이 바뀌어도 창이 남지 않게 한다.
    setOpened(false);
    void refresh();
  }, [refresh, at]);
  usePolling(refresh, CHECK_MS);

  const mark = async (keys: string[], read: boolean) => {
    // 읽는 중이던 이전 목록이 방금 누른 것을 덮지 않게 한다.
    latest.current += 1;
    setItems((now) => now?.map((item) => (keys.includes(item.key) ? { ...item, read } : item)) ?? null);
    try {
      await call("PUT", "/inbox", { keys, read });
    } finally {
      void refresh();
    }
  };
  const unread = items?.filter((item) => !item.read).length ?? 0;
  const open = useCallback(() => {
    setOpened(true);
    void refresh();
  }, [refresh]);
  return (
    <Context value={{ unread, refresh: () => void refresh(), open }}>
      {children}
      <p role="status" className="sr-only">
        {unread > 0 && `새 알림 ${unread}개`}
      </p>
      {opened && <Panel items={items} problem={problem} onRetry={() => void refresh()} onMark={mark} onClose={() => setOpened(false)} />}
    </Context>
  );
}

const ROUND = "press relative grid size-11 shrink-0 place-items-center rounded-xl text-soft hover:bg-leaf";

/** 옆 메뉴가 없는 휴대폰에서 위쪽 줄에 나오는 종. */
export function InboxBell() {
  const { unread, open } = useInbox();
  return (
    <button type="button" className={ROUND} aria-haspopup="dialog" aria-label={unread > 0 ? `알림, 새 알림 ${unread}개` : "알림"} onClick={open}>
      <Icon name="bell" className="size-6" />
      {unread > 0 && (
        <span className="absolute -top-0.5 -right-1 min-w-6 rounded-full bg-sun px-1 text-center text-base leading-6 font-semibold text-sun-ink ring-2 ring-white">
          {unread > 9 ? "9+" : unread}
        </span>
      )}
    </button>
  );
}

interface PanelProps {
  items: Item[] | null;
  problem: string | null;
  onRetry: () => void;
  onMark: (keys: string[], read: boolean) => Promise<void>;
  onClose: () => void;
}

/** 오른쪽에 작게 뜨는 창. 화면은 그대로 있고, 밖을 누르거나 Esc를 누르면 닫힌다. */
function Panel(props: PanelProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
    title.current?.focus();
  }, []);
  // 창이 스스로 닫혀야 창을 연 버튼으로 초점이 돌아간다.
  const close = () => dialog.current?.close();
  return (
    <dialog
      ref={dialog}
      aria-labelledby="inbox"
      onClose={props.onClose}
      onClick={(event) => event.target === dialog.current && close()}
      className="rise inset-auto top-4 right-4 w-100 max-w-[calc(100vw-2rem)] overflow-hidden rounded-3xl bg-white text-ink shadow-float backdrop:bg-transparent! phone:inset-x-0 phone:top-auto phone:bottom-0 phone:w-full phone:max-w-none phone:rounded-b-none phone:backdrop:bg-ink/25!"
    >
      <ToastHost>
        <div className="flex max-h-[calc(100dvh-2rem)] flex-col phone:max-h-[85dvh]">
          <List {...props} onClose={close} heading={title} />
        </div>
      </ToastHost>
    </dialog>
  );
}

function List({ items, problem, onRetry, onMark, onClose, heading }: PanelProps & { heading: React.RefObject<HTMLHeadingElement | null> }) {
  const toast = useToast();
  // 읽어도 창을 닫을 때까지는 자리를 옮기지 않는다. 누르던 목록이 움직이면 다른 것을 누르기 쉽다.
  const fresh = useRef(new Set<string>());
  for (const item of items ?? []) if (!item.read) fresh.current.add(item.key);
  const news = (items ?? []).filter((item) => fresh.current.has(item.key));
  const seen = (items ?? []).filter((item) => !fresh.current.has(item.key));
  const unread = news.filter((item) => !item.read).map((item) => item.key);
  const mark = (keys: string[], read = true) => onMark(keys, read).catch((error: unknown) => toast({ text: messageOf(error) }));
  const readAll = async () => {
    await mark(unread);
    toast({ text: "모두 읽음으로 표시했습니다.", undo: () => void mark(unread, false) });
  };
  const rows = (list: Item[]) => list.map((item) => <Row key={item.key} item={item} onRead={() => !item.read && void mark([item.key])} onLeave={onClose} />);
  return (
    <>
      <header className="flex shrink-0 items-center gap-1 border-b border-line py-2 pr-2 pl-5">
        <h2 id="inbox" ref={heading} tabIndex={-1} className="mr-auto text-xl font-bold tracking-tight outline-none">
          알림
        </h2>
        {unread.length > 0 && (
          <Button tone="text" onClick={() => void readAll()}>
            모두 읽음
          </Button>
        )}
        <button type="button" className={ROUND} aria-label="알림 창 닫기" onClick={onClose}>
          <Icon name="x" />
        </button>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-2 pb-4">
        {items === null ? (
          <div className="px-3 py-8 text-center">
            <p>{problem ?? "불러오는 중"}</p>
            {problem && (
              <Button tone="plain" className="mt-3" onClick={onRetry}>
                다시 시도
              </Button>
            )}
          </div>
        ) : (
          <>
            {news.length === 0 && (
              <div className="px-3 py-6 text-center">
                <p className="font-semibold">새 알림이 없습니다</p>
                <p className="mt-1 text-soft">맡은 순서, 확인할 일, 관리자가 보낸 알림이 여기에 모입니다.</p>
              </div>
            )}
            {news.length > 0 && <Group name="새 알림">{rows(news)}</Group>}
            {seen.length > 0 && <Group name="확인한 알림">{rows(seen)}</Group>}
          </>
        )}
      </div>
    </>
  );
}

const Group = ({ name, children }: { name: string; children: ReactNode }) => (
  <section className="mt-2 first:mt-0">
    <h3 className="px-3 pt-2 pb-1 text-base font-medium text-soft">{name}</h3>
    <ul>{children}</ul>
  </section>
);

function Row({ item, onRead, onLeave }: { item: Item; onRead: () => void; onLeave: () => void }) {
  const [whole, setWhole] = useState(false);
  const look = "press flex w-full items-start gap-3 rounded-2xl px-3 py-3 text-left leading-snug hover:bg-leaf";
  const inside = (
    <>
      <Icon name={item.href ? iconFor(item.href) : "megaphone"} className="mt-0.5 size-5.5 text-button" />
      <span className="min-w-0 flex-1">
        <span className={`block ${item.read ? "" : "font-semibold"}`}>{item.title}</span>
        {item.text && <span className={`mt-1 block whitespace-pre-line ${whole ? "" : "line-clamp-3"}`}>{item.text}</span>}
        {item.at && <span className="mt-1 block text-base text-soft">{when(item.at)}</span>}
      </span>
      {!item.read && (
        <span className="mt-2 size-2.5 shrink-0 rounded-full bg-[#e0a800]">
          <span className="sr-only">읽지 않음</span>
        </span>
      )}
    </>
  );
  return (
    <li>
      {item.href ? (
        <a
          href={item.href}
          className={look}
          onClick={() => {
            onRead();
            onLeave();
          }}
        >
          {inside}
        </a>
      ) : (
        <button
          type="button"
          aria-expanded={whole}
          className={look}
          onClick={() => {
            onRead();
            setWhole(!whole);
          }}
        >
          {inside}
        </button>
      )}
    </li>
  );
}

/** 오늘 온 것은 시각을, 그 전의 것은 날짜와 시각을 보여 준다. */
const when = (at: string) => {
  const day = new Date(at).toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });
  const time = new Date(at).toLocaleTimeString("ko-KR", { hour: "numeric", minute: "2-digit", timeZone: "Asia/Seoul" });
  return day === todayInKorea() ? `오늘 ${time}` : momentOf(at);
};
