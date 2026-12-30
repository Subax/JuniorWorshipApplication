import type { ReactNode } from "react";
import { Icon } from "../icons";
import { Field, LinkButton } from "../ui";
import { keptOrders } from "./kept";

/** 서버가 받는 이름과 같은 규칙. */
const NAME = /^[가-힣A-Za-z][가-힣A-Za-z .'-]*$/;
export const PHONE = /^01\d{8,9}$/;

export const won = (amount: number) => `${amount.toLocaleString("ko-KR")}원`;
const dashed = (digits: string) =>
  digits.length < 4 ? digits : digits.length < 8 ? `${digits.slice(0, 3)}-${digits.slice(3)}` : `${digits.slice(0, 3)}-${digits.slice(3, -4)}-${digits.slice(-4)}`;

/** 이름과 학년에서 고칠 것. 없으면 null. */
export const childProblem = (child: string, grade: number | null) =>
  !child ? "아이 이름을 적어 주세요." : !NAME.test(child) ? "이름은 한글이나 영문으로 적어 주세요." : grade === null ? "학년을 선택해 주세요." : null;

export const PhoneField = ({ value, onChange }: { value: string; onChange: (digits: string) => void }) => (
  <Field
    label="보호자 휴대폰 번호"
    hint="신청과 입금 안내를 받을 번호입니다."
    type="tel"
    inputMode="numeric"
    autoComplete="tel-national"
    placeholder="010-0000-0000"
    value={dashed(value)}
    onChange={(event) => onChange(event.target.value.replace(/\D/g, "").slice(0, 11))}
  />
);

export const Agree = ({ checked, onChange, title, children }: { checked: boolean; onChange: (checked: boolean) => void; title: string; children?: ReactNode }) => (
  <div className="p-4">
    <label className="flex min-h-12 items-center gap-3 leading-snug font-semibold">
      <input type="checkbox" className="size-7 shrink-0 accent-button" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      {title}
    </label>
    {children}
  </div>
);

/** 보관 기간의 문구. 며칠인지 모르면 정한 기간이 있다는 것만 적는다. */
export const keptUntil = (from: string, days?: number) => `${from} ${days ? `${days}일` : "교회가 정한 기간(최대 1년)"}까지. 그 뒤 삭제합니다.`;

/** 동의를 받을 때 알려야 하는 내용. */
export const Consent = ({ items, uses, kept, sent, refusal }: { items: string; uses: string; kept: string; sent?: string; refusal: string }) => (
  <>
    <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-base leading-snug text-soft">
      <dt className="font-semibold">항목</dt>
      <dd>{items}</dd>
      <dt className="font-semibold">쓰는 곳</dt>
      <dd>{uses}</dd>
      <dt className="font-semibold">보관</dt>
      <dd>{kept}</dd>
      {sent && (
        <>
          <dt className="font-semibold">카톡 발송</dt>
          <dd>{sent}</dd>
        </>
      )}
    </dl>
    <p className="mt-2 text-base leading-snug text-soft">{refusal}</p>
  </>
);

/** 링크를 다시 누른 보호자는 대부분 계좌나 입금 확인을 찾는다. */
export function Mine({ token, note }: { token: string; note?: string }) {
  const mine = keptOrders().filter((each) => each.token === token);
  if (mine.length === 0) return null;
  return (
    <section className="mb-7 rounded-3xl bg-leaf p-4">
      <h2 className="px-1 font-semibold">이 휴대폰에서 신청한 내역</h2>
      <ul className="mt-2 space-y-2">
        {mine.map((each) => (
          <li key={each.receipt}>
            <LinkButton href={`#/my-order/${encodeURIComponent(each.receipt)}`} className="w-full">
              {each.deposit_name} 신청 확인
              <Icon name="chevron-right" className="size-5" />
            </LinkButton>
          </li>
        ))}
      </ul>
      {note && <p className="mt-3 px-1 text-base text-soft">{note}</p>}
    </section>
  );
}
