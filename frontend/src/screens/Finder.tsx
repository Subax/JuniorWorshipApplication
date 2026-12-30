import { useId, useState } from "react";
import { type Church, type Me, type Student, get } from "../api";
import { matches } from "../hangul";
import { Icon, type IconName } from "../icons";
import { hrefOf, menusFor, pagesFor, partsOf } from "../menu";
import { useOpens } from "../modules";
import { classOf } from "./child/student";
import { TextInput } from "../ui";

interface Hit {
  href: string;
  icon: IconName;
  name: string;
  note: string;
  words: string;
}
const SHOWN = 7;

const REGISTER: Hit = { href: "#/children/new", icon: "user-round-plus", name: "학생 등록", note: "아이들", words: "새 학생 추가" };

function hitsIn(church: Church, me: Me, students: Student[], text: string, documents: boolean): Hit[] {
  if (!text.trim()) return [];
  const pages = menusFor(me, church).flatMap((menu) =>
    pagesFor(menu, me, church).flatMap((page) => [
      { href: hrefOf(page), icon: page.icon, name: page.name, note: menu.name, words: page.words ?? page.parts?.[0].words ?? "" },
      ...partsOf(page, church)
        .filter((part) => part.name !== page.name)
        .map((part) => ({ href: hrefOf(page, part), icon: page.icon, name: part.name, note: page.name, words: part.words ?? "" })),
    ]),
  );
  const children = students.map((student) => ({
    href: `#/children/${student.id}`,
    icon: "user-round" as const,
    name: student.name,
    note: classOf(student),
    words: "",
  }));
  const rank = (hit: Hit) => [matches(hit.name, text), matches(hit.note, text), hit.words.includes(text.trim())].indexOf(true);
  return [...pages, ...(documents ? [REGISTER, ...children] : [])]
    .filter((hit) => rank(hit) >= 0)
    .sort((a, b) => rank(a) - rank(b))
    .slice(0, SHOWN);
}

/** 메뉴와 아이를 이 기기 안에서만 찾는다. 적은 말은 어디에도 보내지 않는다. */
export function Finder({ church, me }: { church: Church; me: Me }) {
  const [text, setText] = useState("");
  const [students, setStudents] = useState<Student[] | null>(null);
  const [at, setAt] = useState(0);
  const list = useId();
  /** 아이 문서를 숨긴 선생님은 메뉴만 찾는다. */
  const children = useOpens()("#/children");
  const hits = hitsIn(church, me, students ?? [], text, children);
  const asked = text.trim() !== "";
  const chosen = hits[Math.min(at, hits.length - 1)];

  return (
    <form
      role="search"
      className="relative z-20 mx-auto max-w-172 phone:absolute phone:inset-x-3 phone:bottom-2.5"
      onSubmit={(event) => {
        event.preventDefault();
        if (chosen) location.hash = chosen.href;
      }}
    >
      <div className="flex items-center gap-2 rounded-[1.625rem] bg-white p-2.5 pl-5 shadow-[0_0_0_1px_var(--color-rim),var(--shadow-lift)] focus-within:shadow-[0_0_0_2px_var(--color-button),var(--shadow-lift)] phone:rounded-3xl phone:p-2 phone:pl-4">
        <TextInput
          role="combobox"
          aria-label={children ? "메뉴와 아이 찾기" : "메뉴 찾기"}
          aria-expanded={asked}
          aria-controls={list}
          aria-activedescendant={chosen && `${list}-${hits.indexOf(chosen)}`}
          placeholder={children ? "메뉴나 아이 이름을 적어 주세요" : "메뉴 이름을 적어 주세요"}
          className="min-h-11 w-full min-w-0 flex-1 bg-transparent text-lg outline-none placeholder:text-soft placeholder:opacity-100"
          value={text}
          onFocus={() => children && !students && void get<Student[]>("/students").then(setStudents, () => undefined)}
          onChange={(event) => {
            setText(event.target.value);
            setAt(0);
          }}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing || hits.length === 0) return;
            const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
            if (step === undefined) return;
            event.preventDefault();
            setAt((at + step + hits.length) % hits.length);
          }}
        />
        <button
          type="submit"
          disabled={!chosen}
          className="press flex min-h-11.5 shrink-0 items-center gap-1.5 rounded-2xl bg-button px-4 font-semibold text-white hover:bg-button-dark disabled:bg-leaf disabled:text-soft disabled:opacity-100"
        >
          이동
          <Icon name="arrow-right" className="size-4.5" />
        </button>
      </div>
      {asked && (
        <ul
          id={list}
          role="listbox"
          aria-label="찾은 것"
          className="rise absolute inset-x-0 top-full mt-2 rounded-3xl bg-white p-2 shadow-[0_0_0_1px_var(--color-line),var(--shadow-float)] phone:top-auto phone:bottom-full phone:mt-0 phone:mb-2"
        >
          {hits.map((hit, index) => (
            <li key={`${hit.href}-${hit.name}`} id={`${list}-${index}`} role="option" aria-selected={hit === chosen}>
              <a
                href={hit.href}
                tabIndex={-1}
                className={`flex min-h-12 items-center gap-3.5 rounded-xl px-3.5 hover:bg-leaf ${hit === chosen ? "bg-leaf" : ""}`}
              >
                <Icon name={hit.icon} className="size-5.5 text-button" />
                <span className="font-medium">{hit.name}</span>
                <span className="ml-auto text-soft">{hit.note}</span>
              </a>
            </li>
          ))}
          {hits.length === 0 && <li className="px-3.5 py-3 text-soft">찾는 {children ? "메뉴나 아이가" : "메뉴가"} 없습니다.</li>}
        </ul>
      )}
    </form>
  );
}
