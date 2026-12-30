import { useState } from "react";
import { post } from "../../api";
import { Actions, Button, Dialog, Field, Loaded, Notice, Problem, plainDate, useAttempt, useLoad, useToast } from "../../ui";

export interface ExpiredOffer {
  id: number;
  name: string;
  closes_on: string;
  kept_until: string;
  /** 이름과 연락처가 남아 있는 사람. */
  people: number;
}

/** 보관 기한이 지난 신청자의 이름과 연락처. 관리자가 확인한 뒤에만 지운다. */
export function Expired() {
  const [load, reload] = useLoad<ExpiredOffer[]>("/orders/expired");
  const [chosen, setChosen] = useState<ExpiredOffer | null>(null);
  const toast = useToast();
  return (
    <div className="w-full max-w-184">
      <p className="mb-5 text-soft">보관 기한이 지난 신청입니다. 이름, 연락처, 입금자명을 삭제하고 권수와 금액만 남깁니다.</p>
      <Loaded load={load} retry={reload}>
        {(offers) =>
          offers.length === 0 ? (
            <Notice icon="circle-check" title="보관 기한이 지난 신청이 없습니다." />
          ) : (
            <ul className="divide-y divide-line border-y border-line">
              {offers.map((offer) => (
                <li key={offer.id} className="flex flex-wrap items-center gap-3 py-3">
                  <span className="min-w-52 flex-1 leading-snug">
                    <b className="block text-lg leading-snug font-semibold">{offer.name}</b>
                    <span className="text-soft">
                      {offer.people}명, {plainDate(offer.kept_until)}까지 보관
                    </span>
                  </span>
                  <Button tone="danger" icon="trash-2" className="phone:w-full" onClick={() => setChosen(offer)}>
                    신청자 정보 삭제
                  </Button>
                </li>
              ))}
            </ul>
          )
        }
      </Loaded>
      {chosen && (
        <Dialog title="신청자 정보 삭제" onClose={() => setChosen(null)}>
          <Forget
            offer={chosen}
            onClose={() => setChosen(null)}
            onDone={async () => {
              await reload();
              setChosen(null);
              toast({ text: "신청자 정보를 삭제했습니다." });
            }}
          />
        </Dialog>
      )}
    </div>
  );
}

/** 되돌릴 수 없는 일이라 비밀번호를 다시 확인한다. */
function Forget({ offer, onDone, onClose }: { offer: ExpiredOffer; onDone: () => Promise<void>; onClose: () => void }) {
  const [password, setPassword] = useState("");
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        await post(`/orders/offers/${offer.id}/forget`, { password });
        await onDone();
      })}
    >
      <p>
        <b className="font-semibold">{offer.name}</b> 신청자 {offer.people}명의 이름, 연락처, 입금자명을 삭제합니다. 신청과 연결하지 않은 그 무렵의 입금 기록도 함께 삭제합니다. 되돌릴 수 없습니다.
      </p>
      <Field label="내 비밀번호" type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} />
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" tone="danger" disabled={busy}>
          삭제
        </Button>
      </Actions>
    </form>
  );
}
