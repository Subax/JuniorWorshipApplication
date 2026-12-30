import { useState } from "react";
import { post } from "../../api";
import { Bar, Button, Field, LinkButton, Problem, todayInKorea, useAttempt } from "../../ui";
import type { Offer, OfferFields, Overview } from "./order";

/** 적는 동안의 값. 가격은 비어 있을 수 있어 글자로 둔다. */
export interface Draft extends Omit<OfferFields, "price"> {
  price: string;
}
export const draftOf = ({ name, price, closes_on, note }: OfferFields): Draft => ({ name, price: `${price}`, closes_on, note });
export const bodyOf = (draft: Draft): OfferFields => ({ ...draft, price: Number(draft.price) });

export function Fields({ draft, onChange, priceFixed = false }: { draft: Draft; onChange: (draft: Draft) => void; priceFixed?: boolean }) {
  return (
    <div className="space-y-5">
      <Field label="이름" placeholder="예: 1~2월 QT책" required maxLength={40} autoComplete="off" value={draft.name} onChange={(event) => onChange({ ...draft, name: event.target.value })} />
      <div className="grid grid-cols-2 gap-4 phone:grid-cols-1">
        <Field
          label="한 권 가격 (원)"
          hint={priceFixed ? "이미 신청이 있어 바꿀 수 없습니다." : undefined}
          inputMode="numeric"
          placeholder="예: 12,000"
          required
          disabled={priceFixed}
          autoComplete="off"
          value={draft.price && Number(draft.price).toLocaleString("ko-KR")}
          onChange={(event) => onChange({ ...draft, price: event.target.value.replace(/\D/g, "").slice(0, 7) })}
        />
        <Field label="마감일" type="date" required min={todayInKorea()} value={draft.closes_on} onChange={(event) => onChange({ ...draft, closes_on: event.target.value })} />
      </div>
      <label className="block">
        <span className="font-semibold">보호자에게 보일 안내 (선택)</span>
        <textarea
          rows={3}
          maxLength={300}
          placeholder="예: 책은 주일 예배 뒤에 나누어 드립니다."
          className="field mt-1 leading-relaxed"
          value={draft.note}
          onChange={(event) => onChange({ ...draft, note: event.target.value })}
        />
      </label>
    </div>
  );
}

/** 계좌가 없으면 신청을 받을 수 없다. */
export const NoAccount = ({ admin }: { admin: boolean }) => (
  <div className="mb-7 flex flex-wrap items-center gap-x-4 gap-y-3 rounded-2xl bg-sun p-4 text-sun-ink">
    <p className="min-w-52 flex-1 leading-snug">
      <b className="block font-semibold">입금받을 계좌가 아직 없습니다</b>
      {admin ? "계좌를 먼저 입력해야 신청을 받을 수 있습니다." : "관리자 선생님께 설정의 '신청과 입금 계좌' 입력을 부탁해 주세요."}
    </p>
    {admin && (
      <LinkButton icon="wallet" href="#/rules/orders">
        계좌 입력
      </LinkButton>
    )}
  </div>
);

export function NewOffer({ overview, admin, onAdded }: { overview: Overview; admin: boolean; onAdded: () => Promise<void> }) {
  const [draft, setDraft] = useState<Draft>({ name: "", price: "", closes_on: "", note: "" });
  const { busy, problem, submit } = useAttempt();
  const last = overview.offers.find((offer) => offer.state !== "draft") ?? overview.offers[0];
  return (
    <form
      className="flex flex-1 flex-col"
      onSubmit={submit(async () => {
        const made = await post<Offer>("/orders/offers", bodyOf(draft));
        await onAdded();
        location.hash = `#/orders/${made.id}`;
      })}
    >
      <div className="w-full max-w-160 pb-2">
        {!overview.account_ready && <NoAccount admin={admin} />}
        {last && (
          <div className="mb-6 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-paper p-4">
            <p className="min-w-52 flex-1 leading-snug">
              <b className="block font-semibold">{last.name}</b>
              <span className="text-soft">이름, 가격, 안내를 그대로 가져온 뒤 고칠 수 있습니다.</span>
            </p>
            <Button tone="plain" icon="history" onClick={() => setDraft({ ...draftOf(last), closes_on: draft.closes_on })}>
              지난 호 불러오기
            </Button>
          </div>
        )}
        <Fields draft={draft} onChange={setDraft} />
      </div>
      <Bar
        title="저장해도 바로 공개되지 않습니다"
        note={
          <>
            다음 화면에서 확인하고 신청을 받기 시작합니다.
            <Problem>{problem}</Problem>
          </>
        }
      >
        <Button type="submit" icon="check" disabled={busy}>
          저장
        </Button>
      </Bar>
    </form>
  );
}
