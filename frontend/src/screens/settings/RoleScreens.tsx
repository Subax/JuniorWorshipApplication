import { Fragment, useState } from "react";
import type { Church, Duties, Me, TeacherAccount } from "../../api";
import { Icon } from "../../icons";
import { MENUS, type Menu, type Page, menusFor, pagesFor, partsFor } from "../../menu";
import { Actions, Button, Choices, Dialog, Section, useLoad } from "../../ui";
import { type Values, useDraft } from "./drafts";

type Role = Duties | "none";
export const ROLE_NAMES: Record<Role, string> = { homeroom: "담임", pastor: "교역자", events: "행사 담당", broadcast: "방송반", none: "역할 없음" };
const who = (role: Role) => (role === "none" ? "역할 없는 선생님" : `${ROLE_NAMES[role]} 선생님`);
const ROLES = Object.entries(ROLE_NAMES).map(([value, label]) => ({ value: value as Role, label }));

/** 그 역할 하나만 맡은 선생님. 메뉴가 어떻게 보이는지 미리 그릴 때 쓴다. */
const someone = (role: Role, closed: string[]): Me => ({
  id: 0,
  name: "",
  role: "teacher",
  dedicated: false,
  password_temporary: false,
  view_only: false,
  roles: role === "none" ? [] : [role],
  closed,
});

/** 역할에게 보이거나 숨길 수 있는 메뉴. 홈과 설정은 고를 수 없고, 쓰지 않는 기능은 나오지 않는다. */
const choosable = (church: Church): { menu: Menu; pages: Page[] }[] => {
  const everything: Me = { ...someone("none", []), role: "admin" };
  return MENUS.filter((menu) => menu.place === "work")
    .map((menu) => ({ menu, pages: pagesFor(menu, everything, church).filter((page) => page.route !== "") }))
    .filter(({ pages }) => pages.length > 0);
};
const allowed = (page: Page, role: Role) => !page.roles || (role !== "none" && page.roles.includes(role));

/** 변경 기록에 적는 글. */
export function hiddenText({ hidden }: Values["screens"]): string {
  const names = new Map(MENUS.flatMap((menu) => menu.pages.map((page) => [page.route, page.name])));
  const lines = ROLES.filter(({ value }) => hidden[value].length > 0).map(({ value, label }) => `${label}: ${hidden[value].map((route) => names.get(route)).join(", ")} 숨김`);
  return lines.join(". ") || "모두 보임";
}

/** 역할마다 볼 화면을 고른다. 숨기기만 하며, 관리자의 설정과 역할이 없어 볼 수 없는 화면은 여기에서 켤 수 없다. */
export function RoleScreens({ church }: { church: Church }) {
  const [role, setRole] = useState<Role>("homeroom");
  const [{ hidden }, change] = useDraft("screens");
  const [previewing, setPreviewing] = useState(false);
  const closed = hidden[role];
  const menus = choosable(church);
  const show = (route: string, on: boolean) =>
    change({ hidden: { ...hidden, [role]: on ? closed.filter((each) => each !== route) : [...closed, route].sort() } });
  return (
    <div className="w-full max-w-184">
      <p className="mb-4">
        역할마다 볼 화면을 고릅니다. 숨긴 화면은 메뉴, 홈, 찾기에 나오지 않고 주소를 직접 입력해도 열리지 않습니다. 관리자에게는 언제나 모두 보입니다.
      </p>
      <AdminOnly church={church} />
      <Choices label="어느 선생님의 화면을 고를까요?" options={ROLES} value={role} onChange={setRole} />
      <Members role={role} />
      <Section
        title={`${who(role)}의 메뉴`}
        icon="list-checks"
        action={
          <Button tone="plain" icon="eye" onClick={() => setPreviewing(true)}>
            미리 보기
          </Button>
        }
      >
        <div className="border-t border-line">
          {menus.map(({ menu, pages }) => (
            <fieldset key={menu.name} className="grid grid-cols-[9.5rem_minmax(0,1fr)] gap-x-4 border-b border-line py-2 phone:block">
              <legend className="contents">
                <span className="flex min-h-13 items-center gap-2.5 self-start font-semibold phone:min-h-11">
                  <Icon name={menu.icon} className="size-5.5 text-button" />
                  {menu.name}
                </span>
              </legend>
              <ul className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,15.5rem),1fr))] gap-x-4">
                {pages.map((page) => (
                  <li key={page.route}>
                    {allowed(page, role) ? (
                      <Switch name={page.name} on={!closed.includes(page.route)} onChange={(on) => show(page.route, on)} />
                    ) : (
                      <NotAllowed page={page} />
                    )}
                  </li>
                ))}
              </ul>
            </fieldset>
          ))}
        </div>
        <p className="mt-3 text-soft">홈과 내 설정은 언제나 보입니다. 쓰지 않는 기능은 목록에 나오지 않습니다.</p>
      </Section>
      {previewing && (
        <Dialog title={`${who(role)}에게 보이는 메뉴`} onClose={() => setPreviewing(false)}>
          <Preview church={church} me={someone(role, closed)} />
          <Actions>
            <Button tone="plain" onClick={() => setPreviewing(false)}>
              닫기
            </Button>
          </Actions>
        </Dialog>
      )}
    </div>
  );
}

const Switch = ({ name, on, onChange }: { name: string; on: boolean; onChange: (on: boolean) => void }) => (
  <label className="press flex min-h-13 items-center gap-3 rounded-xl px-2 hover:bg-paper">
    <input type="checkbox" className="size-6 shrink-0 accent-button" checked={on} onChange={(event) => onChange(event.target.checked)} />
    <span className={`flex-1 leading-snug font-medium ${on ? "" : "text-soft"}`}>{name}</span>
    <span aria-hidden className={`rounded-full px-3 text-base leading-8 font-medium ${on ? "bg-leaf" : "text-soft inset-ring inset-ring-rim"}`}>
      {on ? "보임" : "숨김"}
    </span>
  </label>
);

/** 원래의 권한이 없는 화면. 여기에서 넓히지 못하므로 켜는 칸 대신 까닭을 적는다. */
const NotAllowed = ({ page }: { page: Page }) => (
  <p className="flex min-h-13 items-center gap-3 px-2 py-1.5 leading-snug text-soft">
    <Icon name="lock" className="mx-0.5 size-5 shrink-0" />
    <span>
      <span className="block font-medium">{page.name}</span>
      {page.roles!.map((role) => ROLE_NAMES[role]).join(", ")} 역할이 있어야 볼 수 있습니다.
    </span>
  </p>
);

/** 고른 역할의 선생님. 다른 역할도 맡은 선생님은 그 역할에 켜진 화면도 본다. */
function Members({ role }: { role: Role }) {
  const [load] = useLoad<TeacherAccount[]>("/teachers");
  if (load.state !== "ready") return <p className="mt-3 min-h-14" />;
  const people = load.data.filter((each) => each.role === "teacher" && (role === "none" ? each.roles.length === 0 : each.roles.includes(role)));
  const names = (list: TeacherAccount[]) => list.map(({ name }) => name).join(", ");
  const busy = people.filter((each) => each.roles.length > 1);
  return (
    <p className="mt-3 min-h-14 text-soft">
      {people.length > 0 ? `${names(people)} 선생님에게 적용됩니다.` : "지금은 해당하는 선생님이 없습니다."}
      {busy.length > 0 && ` ${names(busy)} 선생님은 다른 역할도 맡고 있어 그 역할에 켜진 화면도 봅니다.`}
    </p>
  );
}

/** 바꾸면 모두에게 영향을 주는 설정. 역할에 열어 주면 권한이 넓어지므로 고르는 칸을 두지 않는다. */
function AdminOnly({ church }: { church: Church }) {
  const pages = MENUS.flatMap((menu) => menu.pages).filter((page) => page.admin);
  return (
    <details className="group mb-5 rounded-2xl bg-paper px-4 inset-ring inset-ring-line">
      <summary className="flex min-h-15 cursor-pointer list-none items-center gap-3 py-2.5 leading-snug">
        <Icon name="lock" className="size-5.5 shrink-0 text-button" />
        <span className="flex-1">
          <b className="block font-semibold">중요한 설정은 관리자에게만 보입니다</b>
          <span className="text-soft">학생 명단, 얼굴 인식, 계좌, 반과 담임, AI 연결 등은 다른 선생님에게 나오지 않습니다.</span>
        </span>
        <Icon name="chevron-right" className="size-5.5 shrink-0 text-edge transition-transform group-open:rotate-90" />
      </summary>
      <ul className="divide-y divide-line border-t border-line pb-1">
        {pages.map((page) => (
          <li key={page.route} className="flex min-h-13 items-center gap-3 py-2.5 leading-snug">
            <Icon name={page.icon} className="size-5.5 shrink-0 text-button" />
            <span className="min-w-0 flex-1">
              <b className="block font-semibold">{page.name}</b>
              <span className="text-soft">{partsFor(page, church).map((part) => part.name).filter((name) => name !== page.name).join(", ") || page.note}</span>
            </span>
            <Icon name="lock" className="size-5 shrink-0 text-soft" />
          </li>
        ))}
      </ul>
    </details>
  );
}

/** 왼쪽 메뉴에 나오는 순서 그대로. */
const Preview = ({ church, me }: { church: Church; me: Me }) => (
  <ul className="divide-y divide-line border-y border-line">
    {menusFor(me, church).map((menu) => {
      const pages = pagesFor(menu, me, church).map((page) => page.name);
      return (
        <li key={menu.name} className="flex min-h-13 items-center gap-3 px-1 py-2 leading-snug">
          <Icon name={menu.icon} className="size-5.5 shrink-0 text-button" />
          <b className="w-24 shrink-0 font-semibold">{menu.name}</b>
          <span className="min-w-0 text-soft">
            {pages.join() !== menu.name &&
              pages.map((name, index) => (
                <Fragment key={name}>
                  {index > 0 && ", "}
                  <span className="whitespace-nowrap">{name}</span>
                </Fragment>
              ))}
          </span>
        </li>
      );
    })}
  </ul>
);
