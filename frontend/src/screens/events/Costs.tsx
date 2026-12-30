import { useEffect, useState } from "react";
import { ApiError, type Me, call } from "../../api";
import { Icon } from "../../icons";
import { Actions, Bar, Button, Choices, Confirm, Dialog, Field, LinkButton, Loaded, Problem, Section, shortDate, todayInKorea, useAttempt, useLoad, useToast } from "../../ui";
import { won } from "../orders/order";
import { type Signup, isOver } from "./event";

interface Receipt {
  id: number;
  spent_on: string;
  amount: number;
  kind: string;
  /** 가게나 업체. */
  shop: string;
  added_by: number;
  teacher: string;
  has_photo: boolean;
}
interface Sheet {
  kinds: string[];
  receipts: Receipt[];
  /** 담당이 아닌 선생님에게는 없다. 그때 receipts는 내가 낸 영수증이다. */
  totals: { income: number; deposits: number; spent: number; left: number; by_kind: Record<string, number> } | null;
}

const NO_KIND = "분류를 선택해 주세요.";

/** 결산. 수입은 연결된 입금에서, 지출은 영수증에서 센다. */
export function Costs({ me, signup }: { me: Me; signup: Signup }) {
  const path = `/events/${signup.id}/receipts`;
  const [load, reload] = useLoad<Sheet>(path);
  /** "new"는 새 영수증. */
  const [open, setOpen] = useState<Receipt | "new" | null>(null);
  const [removing, setRemoving] = useState<Receipt | null>(null);
  const toast = useToast();
  return (
    <Loaded load={load} retry={reload}>
      {({ kinds, receipts, totals }) => (
        <>
          <div className="w-full max-w-208 flex-1 pb-2">
            {totals && <Totals totals={totals} />}
            <Section title={totals ? `영수증 ${receipts.length}장` : "내가 등록한 영수증"}>
              {receipts.length === 0 ? (
                <p className="border-y border-line py-6 text-soft">아직 등록한 영수증이 없습니다. 영수증을 받은 자리에서 휴대폰으로 찍어 두면 결산이 끝납니다.</p>
              ) : (
                <ul className="divide-y divide-line border-y border-line">
                  {receipts.map((receipt) => (
                    <li key={receipt.id}>
                      <button type="button" className="flex min-h-18 w-full items-center gap-4 rounded-xl px-2 py-2.5 text-left leading-snug hover:bg-paper" onClick={() => setOpen(receipt)}>
                        {receipt.has_photo ? (
                          <img src={`/api${path}/${receipt.id}/photo.jpg`} alt="" loading="lazy" className="size-13 shrink-0 rounded-xl object-cover shadow-[0_0_0_1px_var(--color-line)]" />
                        ) : (
                          <span className="grid size-13 shrink-0 place-items-center rounded-xl bg-paper text-soft">
                            <Icon name="file-text" />
                          </span>
                        )}
                        <span className="min-w-0 flex-1">
                          <b className="block text-lg leading-snug font-semibold">{receipt.shop || receipt.kind}</b>
                          <span className="text-soft">
                            {[receipt.shop && receipt.kind, shortDate(receipt.spent_on), totals && `${receipt.teacher} 선생님`].filter(Boolean).join(", ")}
                          </span>
                        </span>
                        <span className="text-lg font-semibold whitespace-nowrap tabular-nums">{won(receipt.amount)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Section>
          </div>
          <Bar title="영수증이 있나요?" note="사진, 금액, 분류만 있으면 됩니다.">
            {totals && (
              <LinkButton icon="file-spreadsheet" className="phone:px-3" href={`/api/events/${signup.id}/settlement.xlsx`}>
                결산표 엑셀
              </LinkButton>
            )}
            <Button icon="camera" className="phone:px-3" onClick={() => setOpen("new")}>
              영수증 등록
            </Button>
          </Bar>
          {open && (
            <Dialog title={open === "new" ? "영수증 등록" : "영수증"} onClose={() => setOpen(null)}>
              <Edit
                before={open === "new" ? null : open}
                kinds={kinds}
                path={path}
                day={isOver(signup) ? signup.ends_on : todayInKorea()}
                can={open === "new" || signup.can_edit || open.added_by === me.id}
                onClose={() => setOpen(null)}
                onRemove={() => {
                  setRemoving(open as Receipt);
                  setOpen(null);
                }}
                onSaved={async () => {
                  await reload();
                  setOpen(null);
                  toast({ text: open === "new" ? "영수증을 등록했습니다." : "영수증을 수정했습니다." });
                }}
              />
            </Dialog>
          )}
          {removing && (
            <Confirm
              title="이 영수증을 삭제할까요?"
              action="삭제"
              onClose={() => setRemoving(null)}
              onConfirm={async () => {
                await call("DELETE", `${path}/${removing.id}`);
                await reload();
                setRemoving(null);
                toast({ text: "영수증을 삭제했습니다." });
              }}
            >
              <p>
                {removing.shop || removing.kind} {won(removing.amount)} 영수증과 사진이 사라지고 결산에서 빠집니다. 되돌릴 수 없습니다.
              </p>
            </Confirm>
          )}
        </>
      )}
    </Loaded>
  );
}

function Totals({ totals: { income, deposits, spent, left, by_kind } }: { totals: NonNullable<Sheet["totals"]> }) {
  const kinds = Object.entries(by_kind);
  return (
    <section className="mb-7">
      <h2 className="text-[1.75rem] leading-tight font-bold tracking-tight">
        {left < 0 ? "모자란 돈 " : "남은 돈 "}
        <em className="text-button not-italic tabular-nums">{won(Math.abs(left))}</em>
      </h2>
      <p className="mt-1.5 text-soft">
        참가비 {deposits}건 {won(income)}, 지출 {won(spent)}
      </p>
      {kinds.length > 0 && (
        <dl className="mt-5 max-w-160 space-y-2.5">
          {kinds.map(([kind, amount]) => (
            <div key={kind} className="grid grid-cols-[5rem_1fr_auto] items-center gap-3">
              <dt className="font-medium">{kind}</dt>
              <dd aria-hidden className="h-3 overflow-hidden rounded-full bg-line">
                <i className="block h-full rounded-full bg-main" style={{ width: `${(amount / kinds[0]![1]) * 100}%` }} />
              </dd>
              <dd className="min-w-24 text-right font-semibold tabular-nums">{won(amount)}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}

function Edit({
  before,
  kinds,
  path,
  day,
  can,
  onSaved,
  onRemove,
  onClose,
}: {
  before: Receipt | null;
  kinds: string[];
  path: string;
  /** 새 영수증에 먼저 적어 두는 날. */
  day: string;
  can: boolean;
  onSaved: () => Promise<void>;
  onRemove: () => void;
  onClose: () => void;
}) {
  const [photo, setPhoto] = useState<File | null>(null);
  const [amount, setAmount] = useState(before ? `${before.amount}` : "");
  const [kind, setKind] = useState<string | null>(before?.kind ?? null);
  const [spentOn, setSpentOn] = useState(before?.spent_on ?? day);
  const [shop, setShop] = useState(before?.shop ?? "");
  const { busy, problem, submit } = useAttempt();
  const picture = usePicture(photo) ?? (before?.has_photo ? `/api${path}/${before.id}/photo.jpg` : null);
  return (
    <form
      onSubmit={submit(async () => {
        if (kind === null) throw new ApiError(422, NO_KIND);
        const body = { spent_on: spentOn, amount: Number(amount), kind, shop: shop.trim() };
        if (before) await call("PUT", `${path}/${before.id}`, body);
        else {
          const form = new FormData();
          for (const [name, value] of Object.entries(body)) form.append(name, `${value}`);
          if (photo) form.append("photo", photo);
          await call("POST", path, form);
        }
        await onSaved();
      })}
    >
      {picture && <img src={picture} alt="영수증 사진" className="mx-auto mb-4 max-h-[45dvh] rounded-2xl shadow-[0_0_0_1px_var(--color-line)]" />}
      {!before && (
        <label className={`press relative mb-5 flex cursor-pointer items-center justify-center gap-2 rounded-2xl px-4 font-semibold text-button outline-2 outline-rim outline-dashed has-focus-visible:outline-button ${photo ? "min-h-12" : "min-h-28"}`}>
          <Icon name="camera" className="size-6" />
          {photo ? "다른 사진 선택" : "영수증 사진 촬영 또는 선택"}
          <input type="file" accept="image/*" className="sr-only" onChange={(event) => setPhoto(event.target.files?.[0] ?? null)} />
        </label>
      )}
      <fieldset disabled={!can} className="space-y-4">
        <Field
          label="금액 (원)"
          inputMode="numeric"
          placeholder="예: 24,000"
          required
          autoComplete="off"
          value={amount && Number(amount).toLocaleString("ko-KR")}
          onChange={(event) => setAmount(event.target.value.replace(/\D/g, "").slice(0, 9))}
        />
        <Choices label="분류" options={kinds.map((name) => ({ value: name, label: name }))} value={kind} onChange={setKind} />
        <div className="grid grid-cols-2 gap-4 phone:grid-cols-1">
          <Field label="쓴 날" type="date" required max={todayInKorea()} value={spentOn} onChange={(event) => setSpentOn(event.target.value)} />
          <Field label="가게 이름 (선택)" autoComplete="off" maxLength={60} value={shop} onChange={(event) => setShop(event.target.value)} />
        </div>
      </fieldset>
      <Problem>{kind !== null && problem === NO_KIND ? null : problem}</Problem>
      <Actions>
        {before && can && (
          <Button tone="text" icon="trash-2" className="mr-auto text-danger" onClick={onRemove}>
            삭제
          </Button>
        )}
        <Button tone="plain" onClick={onClose}>
          {can ? "취소" : "닫기"}
        </Button>
        {can && (
          <Button type="submit" disabled={busy}>
            {busy ? "저장하는 중" : before ? "저장" : "등록"}
          </Button>
        )}
      </Actions>
    </form>
  );
}

/** 고른 사진을 보내기 전에 보여 준다. */
function usePicture(photo: File | null) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!photo) return setUrl(null);
    const made = URL.createObjectURL(photo);
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [photo]);
  return url;
}
