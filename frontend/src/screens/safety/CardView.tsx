import type { ReactNode } from "react";
import { Icon } from "../../icons";
import { Private, useHidden } from "../../privacy";
import { LinkButton, Loaded, useLoad } from "../../ui";
import { classOf } from "../child/student";
import { Incidents } from "./Incidents";
import { type SafetyCard, contactOf, telOf } from "./card";

export function CardView({ id }: { id: number }) {
  const [load, reload] = useLoad<SafetyCard>(`/safety/cards/${id}`);
  return (
    <Loaded load={load} retry={reload}>
      {(card) => <Card card={card} />}
    </Loaded>
  );
}

function Card({ card }: { card: SafetyCard }) {
  return (
    <div className="min-w-0 flex-1 overflow-y-auto">
      <article className="mx-auto max-w-180 px-8 py-7 rail:px-6 phone:px-5 phone:py-5">
        <h2 className="text-[2rem] leading-tight font-bold tracking-tight">
          <Private>{card.name}</Private>
        </h2>
        <p className="mt-1 text-soft">{classOf(card)}</p>
        <Alert card={card} />
        <Calls card={card} />
        <dl className="mt-5 divide-y divide-line border-y border-line">
          <Line name="데려갈 수 있는 사람">{listed(card.pickup_people)}</Line>
          <Line name="귀가 방법">{card.going_home}</Line>
        </dl>
        {card.missing.length > 0 && (
          <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-sun py-3 pr-3 pl-4 leading-snug text-sun-ink">
            <Icon name="triangle-alert" className="size-5.5" />
            <p className="min-w-48 flex-1">
              <b className="block font-semibold">비어 있는 칸 {card.missing.length}개</b>
              {card.missing.join(", ")}
              {!card.can_edit && <span className="mt-1 block">입력은 이 아이의 담임, 교역자, 관리자 선생님이 할 수 있습니다.</span>}
            </p>
            {card.can_edit && (
              <LinkButton href={`#/children/${card.id}`} icon="pencil">
                아이 문서 입력
              </LinkButton>
            )}
          </div>
        )}
        <Incidents studentId={card.id} />
      </article>
    </div>
  );
}

const listed = (names: string[] | null) => (names?.length === 0 ? "없음" : names?.join(", "));

/** 가장 먼저 봐야 하는 것. 알레르기와 건강 주의를 글자 크기로 구분한다. */
function Alert({ card: { allergies, health_note } }: { card: SafetyCard }) {
  const hidden = useHidden();
  const note = health_note !== null && health_note !== "없음" ? health_note : null;
  const calm = !hidden && allergies?.length === 0 && !note;
  return (
    <div className={`mt-4 flex items-start gap-4 rounded-3xl p-5 leading-snug ${hidden ? "bg-paper" : calm ? "bg-leaf" : "bg-sun text-sun-ink"}`}>
      <Icon name={calm ? "circle-check" : "triangle-alert"} className="mt-0.5 size-8" />
      <div className="min-w-0 flex-1">
        <p className="text-[1.625rem] font-bold tracking-tight">
          <Private>{allergies === null ? "알레르기 미입력" : allergies.length > 0 ? `${allergies.join(", ")} 알레르기` : "알레르기 없음"}</Private>
        </p>
        {allergies === null && !hidden && <p>보호자에게 확인해 주세요.</p>}
        {note && (
          <p className="mt-1 text-xl font-semibold">
            <Private wide>{note}</Private>
          </p>
        )}
      </div>
    </div>
  );
}

function Calls({ card }: { card: SafetyCard }) {
  const others = (card.emergency_contacts ?? []).map(contactOf);
  if (!card.phone && others.length === 0) return null;
  const big = "min-h-16 w-full justify-start px-5 py-2 text-left text-lg whitespace-normal!";
  return (
    <section aria-label="전화" className="mt-4 grid grid-cols-2 gap-2.5 phone:grid-cols-1">
      {card.phone && (
        <LinkButton tone="solid" icon="phone" href={telOf(card.phone)} className={`${big} ${others.length % 2 === 0 ? "col-span-full" : ""}`}>
          <Who name={card.guardian ?? "보호자"} phone={card.phone} />
        </LinkButton>
      )}
      {others.map(({ who, phone }, index) =>
        phone ? (
          <LinkButton key={index} icon="phone" href={telOf(phone)} className={big}>
            <Who name={who} phone={phone} />
          </LinkButton>
        ) : (
          <p key={index} className="flex min-h-16 items-center rounded-xl bg-paper px-5 text-lg font-semibold">
            <Private>{who}</Private>
          </p>
        ),
      )}
    </section>
  );
}

const Who = ({ name, phone }: { name: string; phone: string }) => (
  <span className="flex min-w-0 flex-wrap gap-x-3">
    {name}
    <span className="font-normal tabular-nums">
      <Private>{phone}</Private>
    </span>
  </span>
);

const Line = ({ name, children }: { name: string; children: ReactNode }) => (
  <div className="grid min-h-13 grid-cols-[10rem_minmax(0,1fr)] items-center gap-2 py-1.5 leading-snug phone:grid-cols-1 phone:gap-0">
    <dt className="text-soft">{name}</dt>
    <dd className="text-lg font-medium">{children ? <Private>{children}</Private> : <span className="font-normal text-soft">미입력</span>}</dd>
  </div>
);
