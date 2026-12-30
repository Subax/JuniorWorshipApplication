import { type ReactNode, useState } from "react";
import { type Church, call, post } from "../api";
import { Icon } from "../icons";
import { MealPicker, mealsText, periodOf } from "../meals";
import { Actions, Button, Dialog, Problem, momentOf, shortDate, useAttempt, useToast } from "../ui";
import { CancelButton, DepositCard, KeepAddress, type Order } from "./order";
import { Facts, Next, Sheet } from "./parts";

type Event = NonNullable<Order["event"]>;

/** 본인의 행사 신청. 지금 보호자가 할 일을 제목으로 적는다. */
export function MyEvent({
  church,
  receipt,
  path,
  order,
  event,
  reload,
}: {
  church: Church;
  receipt: string;
  path: string;
  order: Order;
  event: Event;
  reload: () => Promise<void>;
}) {
  const { state, number } = order;
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();
  const accept = () =>
    attempt(async () => {
      await post(`${path}/accept`);
      await reload();
      toast({ text: "자리를 수락했습니다." });
    });

  const cancelNote =
    state === "queued" || state === "offered"
      ? "취소하면 대기 순서가 사라집니다. 다시 신청하시면 대기의 맨 뒤에서 시작합니다."
      : `취소한 신청은 되돌릴 수 없습니다.${state === "waiting" ? " 이미 입금하셨다면 취소하지 마시고 담당 선생님께 알려 주세요." : ""}`;
  const manage = (
    <Manage path={path} event={event} reload={reload}>
      {order.can_change ? (
        <CancelButton receipt={receipt} path={path} reload={reload}>
          {cancelNote}
        </CancelButton>
      ) : (
        <p className="w-full text-base text-soft">취소는 담당 선생님께 문의해 주세요.</p>
      )}
    </Manage>
  );
  const details = (
    <Facts
      rows={[
        ["날짜", periodOf(event)],
        ["장소", event.place],
        ["모임", event.gathering],
        ["준비물", event.supplies],
      ]}
    />
  );
  const common = { church, name: order.offer };

  if (state === "cancelled")
    return (
      <Sheet {...common} title="취소된 신청입니다">
        <p>신청 {number}번이 취소되었습니다. 다시 신청하시려면 단톡방의 신청 링크를 열어 주세요.</p>
      </Sheet>
    );
  if (state === "offered")
    return (
      <Sheet
        {...common}
        title="자리가 났습니다. 참석하시겠어요?"
        note={event.answer_by && `${momentOf(event.answer_by)}까지 수락해 주세요. 시간이 지나면 다음 가정에 안내합니다.`}
        action={
          <Next type="button" icon="check" disabled={busy} onClick={accept}>
            자리 수락
          </Next>
        }
      >
        {details}
        <Problem>{problem}</Problem>
        {manage}
      </Sheet>
    );
  if (state === "queued")
    return (
      <Sheet
        {...common}
        title={`대기 ${event.waiting_number}번입니다`}
        note="자리가 나면 순서대로 안내해 드립니다. 입금은 자리가 정해진 뒤에 해 주세요."
        action={<KeepAddress order={order} />}
      >
        <p className="mb-4 flex items-center gap-3 rounded-3xl bg-white p-5 leading-snug shadow-[0_0_0_1px_var(--color-line)]">
          <Icon name="link" className="size-7 text-button" />
          <span className="flex-1">신청 확인 주소를 저장해 주세요. 자리가 나면 이 화면에서 수락합니다.</span>
        </p>
        {details}
        {manage}
      </Sheet>
    );
  if (state === "waiting")
    return (
      <Sheet
        {...common}
        title="아래 계좌로 보내 주세요"
        note={`신청 ${number}번을 접수했습니다. ${shortDate(order.closes_on)}까지 입금해 주세요.`}
        action={<KeepAddress order={order} />}
      >
        <DepositCard order={order} receipt={receipt} />
        <p className="my-6 flex items-center gap-3 rounded-3xl bg-white p-5 leading-snug shadow-[0_0_0_1px_var(--color-line)]">
          <Icon name="clock" className="size-7 text-button" />
          <span>
            <b className="font-semibold">입금 확인 전</b>
            <span className="block text-base text-soft">확인되면 이 화면이 참가 확정으로 바뀝니다. 하루가 지나도 그대로이면 담당 선생님께 알려 주세요.</span>
          </span>
        </p>
        {details}
        {manage}
      </Sheet>
    );
  return (
    <Sheet {...common} title="참가가 확정되었습니다" note={`신청 ${number}번입니다. 행사 날 만나요.`} action={<KeepAddress order={order} />}>
      {details}
      {manage}
    </Sheet>
  );
}

/** 고른 끼니와 변경, 취소. 마감 뒤에는 까닭을 적는다. */
function Manage({ path, event, reload, children }: { path: string; event: Event; reload: () => Promise<void>; children: ReactNode }) {
  const [changing, setChanging] = useState(false);
  const toast = useToast();
  const { meals } = event;
  const chosen = meals.filter((meal) => meal.chosen).map(({ id }) => id);
  const save = async (wanted: number[]) => {
    await call("PUT", `${path}/meals`, { meals: wanted });
    await reload();
  };
  return (
    <section className="mt-6 rounded-3xl bg-white p-5 shadow-[0_0_0_1px_var(--color-line)]">
      {meals.length > 0 && (
        <p className="mb-4 leading-snug">
          <b className="block font-semibold">선택한 끼니</b>
          <span className="text-soft">{mealsText(meals, chosen)}</span>
          {!event.can_change_meals && <span className="mt-1 block text-base text-soft">끼니를 바꾸는 기간이 지났습니다. 담당 선생님께 문의해 주세요.</span>}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        {meals.length > 0 && event.can_change_meals && (
          <Button tone="plain" className="flex-1" onClick={() => setChanging(true)}>
            끼니 변경
          </Button>
        )}
        {children}
      </div>
      {changing && (
        <Dialog title="끼니 변경" onClose={() => setChanging(false)}>
          <ChangeMeals
            event={event}
            before={chosen}
            onClose={() => setChanging(false)}
            onSave={async (wanted) => {
              await save(wanted);
              setChanging(false);
              toast({ text: "끼니를 변경했습니다.", undo: () => void save(chosen) });
            }}
          />
        </Dialog>
      )}
    </section>
  );
}

function ChangeMeals({ event, before, onSave, onClose }: { event: Event; before: number[]; onSave: (chosen: number[]) => Promise<void>; onClose: () => void }) {
  const [chosen, setChosen] = useState(before);
  const { busy, problem, attempt } = useAttempt();
  return (
    <>
      <MealPicker meals={event.meals} chosen={chosen} onChange={setChosen} />
      {event.meals_lock_at && <p className="mt-4 text-soft">{momentOf(event.meals_lock_at)}까지 바꿀 수 있습니다.</p>}
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          닫기
        </Button>
        <Button disabled={busy} onClick={() => attempt(() => onSave(chosen))}>
          변경
        </Button>
      </Actions>
    </>
  );
}
