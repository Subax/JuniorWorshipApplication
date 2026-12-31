import { type CSSProperties, useEffect, useState } from "react";
import { type Backdrop, type Church, type Me, type Question, get, post } from "./api";
import { backdropStyle } from "./church";
import { Emblem, Icon, type IconName } from "./icons";
import { InboxHost, useInbox } from "./inbox";
import { NewLoginNotice } from "./newlogin";
import { type Menu, OLD_ROUTES, hrefOf, menusFor, pagesFor, placeOf } from "./menu";
import { Recent } from "./recent";
import { SettingsFrame } from "./screens/settings/Frame";
import { Avatar, IconButton, LinkTabs, Stage } from "./Stage";
import { useWidth } from "./screen";
import { WaitingHost } from "./waiting";
import { Actions, Button, Dialog, messageOf } from "./ui";

interface Props {
  church: Church;
  me: Me;
  path: string[];
  onLogout: () => void;
  onTablet: () => void;
  onChurch: () => Promise<void>;
}

export function Shell({ church, me, path, onLogout, onTablet, onChurch }: Props) {
  const { rail, tight, phone } = useWidth();
  const [folded, setFolded] = useState(false);
  const [lending, setLending] = useState(false);
  const [questions, setQuestions] = useState(0);
  const [first = "", ...after] = path;
  const [route = "", ...rest] = [...(OLD_ROUTES[first] ?? [first]), ...after];
  useEffect(() => {
    if (me.closed.includes("review")) return;
    get<Question[]>("/review").then((found) => setQuestions(found.length), () => undefined);
  }, [route]);

  const all = route === "more";
  const menus = menusFor(me, church);
  const { menu, page } = placeOf(route, me, church);
  const home = !all && page.route === "";
  const countOf = (each: Menu) => (each.pages.some((one) => one.route === "review") ? questions : 0);
  const lend = () => setLending(true);
  const pages = pagesFor(menu, me, church);
  const firstOf = (each: Menu) => hrefOf(pagesFor(each, me, church)[0]!);
  const tabs = pages.length > 1 && (
    <LinkTabs
      label={`${menu.name} 화면`}
      tabs={pages.map((each) => ({
        href: hrefOf(each),
        name: each.name,
        current: each === page,
        badge: each.route === "review" && questions > 0 && <Count value={questions} />,
      }))}
    />
  );
  const visit = { church, me, rest, tabs, onLogout, onReviewed: setQuestions, onChurch };
  const picture = home ? church.backgrounds.home : null;

  return (
    <div
      data-rail={rail || folded || undefined}
      data-tight={tight || undefined}
      data-phone={phone || undefined}
      className="flex h-dvh flex-col"
    >
      {me.view_only && (
        <p role="note" className="shrink-0 bg-ink px-4 py-1.5 text-center text-base text-white">
          열람 전용 계정입니다. 저장과 수정은 할 수 없습니다.
        </p>
      )}
      <InboxHost at={path.join("/")}>
        <WaitingHost me={me}>
          <div
            className={`flex min-h-0 flex-1 overflow-hidden phone:flex-col ${picture ? "" : home ? "light-home" : "light"}`}
            style={home ? homeStyle(picture) : undefined}
          >
            {!phone && (
              <aside aria-label="메뉴" className="flex w-66 shrink-0 flex-col overflow-y-auto p-3 rail:w-23 rail:px-2.5">
                <div className="flex h-13 shrink-0 items-center gap-2 pl-2 rail:justify-center rail:pl-0">
                  {!(rail || folded) && (
                    <a href="#/" className="flex min-h-11 flex-1 items-center gap-2 font-bold tracking-tight whitespace-nowrap">
                      <Emblem logo={church.logo} />
                      <span className="text-lg">{church.ministry}</span>
                    </a>
                  )}
                  {rail ? (
                    <Emblem logo={church.logo} />
                  ) : (
                    <IconButton icon="panel-left" label={folded ? "메뉴 펼치기" : "메뉴 접기"} onClick={() => setFolded(!folded)} />
                  )}
                </div>
                <nav className="mt-3 space-y-0.5">
                  {menus.filter((each) => each.place === "work").map((each) => (
                    <SideItem key={each.name} href={firstOf(each)} icon={each.icon} current={!all && each === menu} count={countOf(each)}>
                      {each.name}
                    </SideItem>
                  ))}
                </nav>
                <InboxItem />
                <Recent me={me} church={church} path={path} />
                <nav aria-label="기기와 설정" className="mt-auto space-y-0.5 pt-6 rail:pt-2">
                  <SideItem icon="tablet" onClick={lend}>
                    태블릿 화면
                  </SideItem>
                  {menus.filter((each) => each.place === "device").map((each) => (
                    <SideItem key={each.name} href={firstOf(each)} icon={each.icon} current={!all && each === menu}>
                      {each.name}
                    </SideItem>
                  ))}
                </nav>
                <p className="mt-2 flex min-h-14 items-center gap-3 px-2.5 font-semibold rail:justify-center rail:px-0">
                  <Avatar letter={me.name[0]!} />
                  <span className="rail:sr-only">
                    {me.name} 선생님
                    {me.role === "admin" && <span className="block text-base leading-tight font-normal text-soft">관리자</span>}
                    {me.view_only && <span className="block text-base leading-tight font-normal text-soft">열람 전용</span>}
                  </span>
                </p>
              </aside>
            )}
            {all ? (
              <Stage title="전체">
                <Everything church={church} me={me} onTablet={lend} />
              </Stage>
            ) : page.parts ? (
              <SettingsFrame pages={pages} page={page} visit={visit} />
            ) : page.whole ? (
              page.render?.(visit)
            ) : (
              <Stage
                title={menu.name}
                tabs={tabs}
                bare={page.route === "" && <HomeTop motto={church.motto} />}
                scrollKey={path.join("/")}
              >
                {page.render?.(visit)}
              </Stage>
            )}
            {phone && (
              <nav
                aria-label="메뉴"
                className="z-10 flex shrink-0 border-t border-line bg-white px-1 pt-1 pb-[max(0.375rem,env(safe-area-inset-bottom))]"
              >
                {menus.filter((each) => each.thumb).map((each) => (
                  <ThumbItem key={each.name} href={firstOf(each)} icon={each.icon} current={!all && each === menu} count={countOf(each)}>
                    {each.name}
                  </ThumbItem>
                ))}
                <ThumbItem href="#/more" icon="ellipsis" current={all || !menu.thumb} count={0}>
                  전체
                </ThumbItem>
              </nav>
            )}
          </div>
          {!me.view_only && <NewLoginNotice />}
          {lending && <LendDialog onOpened={onTablet} onClose={() => setLending(false)} />}
        </WaitingHost>
      </InboxHost>
    </div>
  );
}

/** 배경 위에서는 흐린 글자가 묻히므로 진한 글자색으로 쓴다. */
const homeStyle = (picture: Backdrop | null) => ({ ...(picture && backdropStyle(picture)), "--color-soft": "var(--color-ink)" }) as CSSProperties;

const today = () => new Date().toLocaleDateString("ko-KR", { month: "long", day: "numeric", weekday: "long", timeZone: "Asia/Seoul" });

const HomeTop = ({ motto }: { motto: string | null }) => (
  <>
    <span className="text-soft">{today()}</span>
    {motto && (
      <span lang="en" className="ml-5 truncate font-semibold tracking-wider text-soft phone:hidden">
        {motto}
      </span>
    )}
  </>
);

/** 화면을 옮기지 않고 오른쪽에 알림 창을 연다. */
function InboxItem() {
  const { unread, open } = useInbox();
  return (
    <div className="mt-3 border-t border-line pt-3 rail:mt-1 rail:pt-1">
      <SideItem icon="bell" count={unread} counted="새 알림" onClick={open}>
        알림
      </SideItem>
    </div>
  );
}

const Count = ({ value, what = "확인할 사진" }: { value: number; what?: string }) => (
  <span className="min-w-6.5 rounded-full bg-sun px-1.5 text-center text-base leading-6.5 font-semibold text-sun-ink">
    <span className="sr-only">{what} </span>
    {value}
  </span>
);

/** 메뉴를 접었을 때와 휴대폰에서는 숫자 대신 점으로 알린다. */
const Dot = () => <span role="img" aria-label="확인할 것 있음" className="absolute top-1.5 left-[calc(50%+0.5rem)] size-2.5 rounded-full bg-[#e0a800] ring-2 ring-white" />;

function SideItem({
  icon,
  href,
  current = false,
  count = 0,
  counted,
  onClick,
  children,
}: {
  icon: IconName;
  href?: string;
  current?: boolean;
  count?: number;
  /** 무엇의 수인지. 화면을 읽어 주는 도구에 쓴다. */
  counted?: string;
  onClick?: () => void;
  children: string;
}) {
  const look = `press relative flex min-h-11 w-full items-center gap-3 rounded-xl px-3 whitespace-nowrap rail:min-h-14 rail:flex-col rail:justify-center rail:gap-0.5 rail:px-0 rail:text-base rail:leading-tight rail:whitespace-normal rail:text-center ${
    current ? "bg-white font-semibold shadow-lift" : "font-medium hover:bg-white/60"
  }`;
  const inside = (
    <>
      <Icon name={icon} className={`size-5.5 ${current ? "text-button" : "text-soft"}`} />
      {children}
      {count > 0 && (
        <>
          <span className="ml-auto rail:hidden">
            <Count value={count} what={counted} />
          </span>
          <span className="hidden rail:block">
            <Dot />
          </span>
        </>
      )}
    </>
  );
  return href ? (
    <a href={href} aria-current={current ? "page" : undefined} className={look}>
      {inside}
    </a>
  ) : (
    <button type="button" onClick={onClick} className={look}>
      {inside}
    </button>
  );
}

const ThumbItem = ({ icon, href, current, count, children }: { icon: IconName; href: string; current: boolean; count: number; children: string }) => (
  <a
    href={href}
    aria-current={current ? "page" : undefined}
    className="relative flex min-h-14 flex-1 flex-col items-center justify-center gap-0.5 rounded-xl text-base leading-tight font-medium whitespace-nowrap text-soft aria-[current]:font-bold aria-[current]:text-ink"
  >
    <Icon name={icon} className={`size-5.5 ${current ? "text-button" : ""}`} />
    {children}
    {count > 0 && <Dot />}
  </a>
);

/** 휴대폰의 '전체'. 아래 메뉴에 없는 화면까지 모두 모아 둔다. */
function Everything({ church, me, onTablet }: { church: Church; me: Me; onTablet: () => void }) {
  const tile = "press flex min-h-26 flex-col items-center justify-center gap-2 rounded-2xl bg-paper p-2 text-center leading-snug font-medium";
  return (
    <div className="min-h-0 flex-1 space-y-6 overflow-y-auto p-6 phone:p-5">
      {menusFor(me, church).filter((menu) => menu.name !== "홈").map((menu) => (
        <section key={menu.name}>
          <h2 className="mb-2 text-lg font-bold">{menu.name}</h2>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(6.5rem,1fr))] gap-2">
            {menu.place === "device" && (
              <button type="button" className={tile} onClick={onTablet}>
                <Icon name="tablet" className="size-5.5 text-button" />
                태블릿 화면
              </button>
            )}
            {pagesFor(menu, me, church).map((page) => (
              <a key={page.route} href={hrefOf(page)} className={tile}>
                <Icon name={page.icon} className="size-5.5 text-button" />
                {page.name}
              </a>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

function LendDialog({ onOpened, onClose }: { onOpened: () => void; onClose: () => void }) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const open = async () => {
    setBusy(true);
    try {
      await post("/student-screen");
      onOpened();
    } catch (error) {
      setProblem(messageOf(error));
      setBusy(false);
    }
  };
  return (
    <Dialog title="태블릿 화면" onClose={onClose}>
      <p>이 기기를 아이들이 쓰는 화면으로 바꿉니다. 돌아올 때는 태블릿 공용 비밀번호나 선생님의 비밀번호를 입력합니다.</p>
      {problem && (
        <p role="alert" className="mt-3 font-semibold text-danger">
          {problem}
        </p>
      )}
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button icon="tablet" disabled={busy} onClick={() => void open()}>
          화면 전환
        </Button>
      </Actions>
    </Dialog>
  );
}
