import { type ReactNode, useState } from "react";
import { call, post } from "../../api";
import { type Meal, MealPicker, mealsText } from "../../meals";
import { Private } from "../../privacy";
import { Actions, Button, Dialog, LinkButton, momentOf, useAction, useToast } from "../../ui";
import { Line, PhoneOf, RELEASE_FIRST, StudentLink, StudentOf } from "../orders/OrderDialog";
import { won } from "../orders/order";
import { StateOf } from "./Applications";
import type { Application, Signup } from "./event";

interface Props {
  row: Application;
  meals: Meal[];
  signup: Signup;
  /** 기다리는 가정이 있으면 취소한 자리는 바로 다음 가정에 안내된다. */
  hasQueue: boolean;
  reload: () => Promise<void>;
  onClose: () => void;
}

/** 신청 한 건: 건강 정보, 끼니 변경, 자리 수락, 취소와 복구. */
export function ApplicationDialog(props: Props) {
  return (
    <Dialog title={`신청 ${props.row.number}번`} onClose={props.onClose}>
      <Body {...props} />
    </Dialog>
  );
}

function Body({ row, meals, signup, hasQueue, reload, onClose }: Props) {
  const [step, setStep] = useState<"meals" | "cancel" | null>(null);
  const [chosen, setChosen] = useState(row.meals);
  const { busy, run } = useAction();
  const toast = useToast();
  const { can_edit, asks } = signup;
  const live = row.state !== "cancelled";
  const act = (work: () => Promise<unknown>, text: string, undo?: () => Promise<unknown>) =>
    run(async () => {
      await work();
      await reload();
      setStep(null);
      toast({ text, undo: undo && (() => void act(undo, "이전으로 되돌렸습니다.")) });
    });
  const saveMeals = (next: number[]) => call("PUT", `/events/${signup.id}/applications/${row.number}/meals`, { meals: next });
  const turn = (to: "cancel" | "restore") => post(`/orders/applications/${row.number}/${to}`);
  // 대기가 있을 때 취소하면 그 자리가 바로 다음 가정에 안내되어 되돌릴 수 없다.
  const final = hasQueue || row.state === "offered" || row.state === "queued";
  const cancel = () => act(() => turn("cancel"), "신청을 취소했습니다.", final ? undefined : () => turn("restore"));

  if (step === "meals")
    return (
      <>
        <MealPicker meals={meals} chosen={chosen} disabled={busy} onChange={setChosen} />
        <Actions>
          <Button tone="plain" onClick={() => setStep(null)}>
            취소
          </Button>
          <Button disabled={busy} onClick={() => act(() => saveMeals(chosen), "끼니를 변경했습니다.", () => saveMeals(row.meals))}>
            끼니 저장
          </Button>
        </Actions>
      </>
    );
  if (step === "cancel")
    return (
      <>
        <p>
          {row.state === "queued" || row.state === "offered"
            ? "대기 순서가 사라집니다. 복구하면 대기의 맨 뒤에서 다시 시작합니다."
            : "이 자리는 바로 다음 가정에 안내됩니다. 복구하면 대기의 맨 뒤에서 다시 시작합니다."}
        </p>
        <Actions>
          <Button tone="plain" onClick={() => setStep(null)}>
            신청 유지
          </Button>
          <Button tone="danger" disabled={busy} onClick={cancel}>
            신청 취소
          </Button>
        </Actions>
      </>
    );
  return (
    <>
      <dl className="divide-y divide-line border-y border-line">
        <Line name="아이">
          {row.child_name ? (
            <>
              <Private>{row.child_name}</Private>{" "}
              <span className="font-normal text-soft">
                {row.grade}학년{row.gender && `, ${row.gender === "남" ? "남자" : "여자"}`}
              </span>
            </>
          ) : (
            "보관 기한이 지나 삭제했습니다."
          )}
        </Line>
        <Line name="상태">
          <StateOf row={row} />
          {row.state === "offered" && <span className="mt-1 block font-normal text-soft">{momentOf(row.offered_until!)}까지 답을 기다립니다</span>}
          <span className="mt-1 block font-normal text-soft">
            {momentOf(row.ordered_at)} 신청{row.paid_amount > 0 && `, 입금 ${won(row.paid_amount)}`}
          </span>
        </Line>
        {row.phone && <PhoneOf phone={row.phone} />}
        {row.bus !== null && <Line name="차량">{row.bus ? "이용함" : "이용하지 않음"}</Line>}
        {meals.length > 0 && live && <Line name="끼니">{mealsText(meals, row.meals)}</Line>}
        {(asks.includes("allergies") || asks.includes("medicine")) && row.child_name && (
          <Line name="건강">
            {row.health_agreed ? (
              <Health>
                {row.allergies && `알레르기 ${row.allergies.join(", ") || "없음"}`}
                {row.medicine !== null && `먹는 약 ${row.medicine || "없음"}`}
              </Health>
            ) : (
              <span className="font-normal">보호자가 동의하지 않아 받지 않았습니다. 식사 전에 직접 확인해 주세요.</span>
            )}
          </Line>
        )}
        {row.child_name && <StudentOf order={row} />}
      </dl>
      {can_edit && live && (
        <div className="mt-4 flex flex-wrap gap-2 empty:hidden">
          {row.state === "offered" && (
            <Button icon="check" disabled={busy} onClick={() => act(() => post(`/events/${signup.id}/applications/${row.number}/accept`), "보호자를 대신해 자리를 수락했습니다.")}>
              자리 수락
            </Button>
          )}
          {meals.length > 0 && (
            <Button
              tone="plain"
              icon="pencil"
              onClick={() => {
                setChosen(row.meals);
                setStep("meals");
              }}
            >
              끼니 변경
            </Button>
          )}
          {row.state === "paid" && (
            <LinkButton icon="wallet" href="#/orders/deposits">
              입금 확인
            </LinkButton>
          )}
        </div>
      )}
      {can_edit && row.child_name && <StudentLink order={row} refresh={reload} />}
      <Actions>
        {can_edit && live && row.state !== "paid" && (
          <Button tone="plain" disabled={busy} onClick={() => (final ? setStep("cancel") : void cancel())}>
            신청 취소
          </Button>
        )}
        {can_edit && !live && row.child_name && (
          <Button tone="plain" icon="undo-2" disabled={busy} onClick={() => act(() => turn("restore"), "신청을 복구했습니다. 정원이 찼으면 대기로 들어갑니다.")}>
            신청 복구
          </Button>
        )}
        <Button tone="plain" onClick={onClose}>
          닫기
        </Button>
      </Actions>
      {can_edit && row.state === "paid" && <p className="mt-3 text-soft">{RELEASE_FIRST}</p>}
    </>
  );
}

const Health = ({ children }: { children: ReactNode[] }) => (
  <Private wide>
    {children.map((line, at) => line && (
      <span key={at} className="block">
        {line}
      </span>
    ))}
  </Private>
);
