import { Field, Picker, Section } from "../../ui";
import { type Values, useDraft } from "./drafts";

type Account = Values["orders"];
const KEEP = [30, 60, 90, 180, 365];

/** 보호자가 입금할 계좌와 신청자 정보의 보관 기한. */
export function OrderAccount() {
  const [orders, change] = useDraft("orders");
  const write = (key: "bank" | "number" | "holder") => (event: React.ChangeEvent<HTMLInputElement>) =>
    change({ ...orders, [key]: key === "number" ? event.target.value.replace(/[^\d-]/g, "") : event.target.value } satisfies Account);
  return (
    <div className="w-full max-w-160">
      <Section title="입금받을 계좌" icon="wallet">
        <p className="mb-4 text-soft">신청을 마친 보호자의 화면과 안내에 나옵니다. 신청을 받는 동안 바꾸면 이미 신청한 분의 화면에도 새 계좌가 나옵니다.</p>
        <div className="grid grid-cols-2 gap-4 phone:grid-cols-1">
          <Field label="은행 이름" autoComplete="off" maxLength={20} value={orders.bank} onChange={write("bank")} />
          <Field label="예금주" autoComplete="off" maxLength={40} value={orders.holder} onChange={write("holder")} />
          <Field label="계좌번호" inputMode="numeric" autoComplete="off" maxLength={30} value={orders.number} onChange={write("number")} />
        </div>
      </Section>
      <Section title="신청자 정보 보관" icon="archive">
        <p className="mb-3 text-soft">마감일부터 이 기간이 지나면 이름과 연락처를 삭제하라고 알려 드립니다. 삭제는 관리자가 직접 확인한 뒤에 합니다.</p>
        <div className="max-w-72">
          <Picker
            label="보관 기간"
            options={[...new Set([...KEEP, orders.keep_days])].sort((a, b) => a - b).map((days) => ({ value: days, label: days === 365 ? "1년" : `${days}일` }))}
            value={orders.keep_days}
            onChange={(keep_days) => change({ ...orders, keep_days })}
          />
        </div>
      </Section>
      <Section title="보호자 안내" icon="message-square-text">
        <label className="flex min-h-15 items-center gap-3 py-2 leading-snug">
          <input
            type="checkbox"
            className="size-6 shrink-0 accent-button"
            checked={orders.auto_send}
            onChange={(event) => change({ ...orders, auto_send: event.target.checked })}
          />
          <span>
            <b className="font-semibold">확인 없이 자동으로 보내기</b>
            <span className="block text-soft">끄면 '보낼 편지함'에서 선생님이 누를 때만 보냅니다.</span>
          </span>
        </label>
        <p className="mt-1 text-soft">카톡으로 보내려면 솔라피 연결과 승인받은 문구가 필요합니다.</p>
      </Section>
    </div>
  );
}
