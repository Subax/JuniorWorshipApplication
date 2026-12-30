import type { ReactNode } from "react";
import { Icon } from "../../icons";
import { monthDay, plainDate } from "../../ui";
import { KINDS, type PageLink, SOURCE_ICONS, type Sentence, type SourceKind, WIKI } from "./data";

/** "2026-01-23부터 2026-01-24까지"를 읽기 쉽게 바꾼다. 같은 해는 한 번만 적는다. */
export const withDays = (value: string) => {
  let year = "";
  return value.replace(/\d{4}-\d\d-\d\d/g, (day) => {
    const text = day.startsWith(year || "-") ? monthDay(day) : plainDate(day);
    year = day.slice(0, 4);
    return text;
  });
};

/** 근거가 된 원본의 글. */
export const Quote = ({ source: { kind, name, text } }: { source: { kind: SourceKind; name: string; text: string } }) => (
  <blockquote className="flex items-start gap-3 leading-snug">
    <Icon name={SOURCE_ICONS[kind]} className="mt-0.5 size-5 text-button" />
    <div className="min-w-0 flex-1">
      <p className="text-soft">{name}</p>
      <p className="whitespace-pre-line">{withDays(text)}</p>
    </div>
  </blockquote>
);

/** 페이지로 가는 버튼들. */
export const PageLinks = ({ pages }: { pages: (Omit<PageLink, "kind"> & { kind?: PageLink["kind"] })[] }) => (
  <ul className="flex flex-wrap gap-2">
    {pages.map((page) => (
      <li key={page.id}>
        <a
          href={`${WIKI}/${page.id}`}
          className="press inline-flex min-h-11.5 items-center gap-2 rounded-xl px-4 py-1.5 leading-snug font-medium inset-ring inset-ring-rim hover:bg-paper"
        >
          <Icon name={page.kind ? KINDS[page.kind].icon : "file-text"} className="size-4.5 text-button" />
          {page.title}
        </a>
      </li>
    ))}
  </ul>
);

/** 앱 기록에서 채운 날짜, 장소, 인원, 비용. */
export const Summary = ({ rows, className = "" }: { rows: { name: string; value: string }[]; className?: string }) => (
  <dl aria-label="요약" className={`divide-y divide-line rounded-3xl bg-paper px-5 py-2 leading-snug inset-ring inset-ring-line ${className}`}>
    {rows.map(({ name, value }) => (
      <div key={name} className="grid grid-cols-[4.5rem_minmax(0,1fr)] gap-3 py-2.5">
        <dt className="text-soft">{name}</dt>
        <dd className="font-medium">{withDays(value)}</dd>
      </div>
    ))}
  </dl>
);

/** 문장을 항목별로 나누어 보여 준다. 글이 없는 항목은 나오지 않는다. */
export const BySection = <T extends Sentence>({ sections, sentences, children }: { sections: string[]; sentences: T[]; children: (sentence: T) => ReactNode }) =>
  sections.map((section) => {
    const here = sentences.filter((sentence) => sentence.section === section);
    return (
      here.length > 0 && (
        <section key={section} className="mt-6 first:mt-0">
          <h3 className="mb-1 text-xl font-bold tracking-tight">{section}</h3>
          <ul className="space-y-1">{here.map(children)}</ul>
        </section>
      )
    );
  });
