import { type ReactNode, useRef, useState } from "react";
import { call, post } from "../../api";
import { Icon } from "../../icons";
import { Private, useNameFor } from "../../privacy";
import { IconButton } from "../../Stage";
import { Actions, Bar, Button, Choices, Confirm, Dialog, Field, Loaded, Problem, useAction, useAttempt, useLoad, useToast } from "../../ui";
import { Chip } from "../orders/order";
import type { Signup } from "./event";

type Kind = "room" | "team";
type Gender = "남" | "여";
interface Child {
  number: number;
  child_name: string | null;
  grade: number | null;
  gender: Gender | null;
  /** 선생님이 직접 옮긴 아이. 초안을 다시 만들어도 그대로 있다. */
  by_hand: boolean;
}
interface Room {
  id: number;
  name: string;
  gender: Gender | null;
  people: Child[];
  /** 남녀가 섞인 방. */
  mixed: boolean;
}
interface Sheet {
  notice: string | null;
  /** 저장해 둔 최대 인원. 아직 정하지 않았으면 null. */
  size: number | null;
  rooms: Room[];
  unplaced: Child[];
}

const WORDS: Record<Kind, { name: string; plural: string; one: string; note: string; size: number }> = {
  room: { name: "방", plural: "방을", one: "방 하나의 최대 인원", note: "남녀를 나누고 가까운 학년끼리 묶습니다.", size: 6 },
  team: { name: "조", plural: "조를", one: "조 하나의 최대 인원", note: "학년과 성별이 고르게 섞이도록 나눕니다.", size: 8 },
};
const GENDERS: Record<Gender, string> = { 남: "남자", 여: "여자" };
/** 최대 인원을 연달아 누르는 동안 기다렸다가 저장한다. */
const SAVE_MS = 600;

/** 방과 조. 초안을 만든 뒤 끌어서 옮기거나, 이름을 눌러 옮길 곳을 고른다. */
export function Rooms({ signup, kind }: { signup: Signup; kind: Kind }) {
  const path = `/events/${signup.id}/rooms/${kind}`;
  const [load, reload] = useLoad<Sheet>(path);
  const base = `#/events/${signup.id}/rooms`;
  return (
    <>
      <nav aria-label="배정 종류" className="mb-5 flex gap-2">
        {(["room", "team"] as const).map((each) => (
          <a
            key={each}
            href={each === "room" ? base : `${base}/team`}
            aria-current={each === kind ? "page" : undefined}
            className="press inline-flex min-h-11.5 items-center rounded-full px-5 font-medium inset-ring inset-ring-rim aria-[current]:bg-leaf-deep aria-[current]:font-semibold aria-[current]:inset-ring-button"
          >
            {WORDS[each].name} 배정
          </a>
        ))}
      </nav>
      <Loaded load={load} retry={reload}>
        {(sheet) => <Board sheet={sheet} kind={kind} path={path} can={signup.can_edit} reload={reload} />}
      </Loaded>
    </>
  );
}

function Board({ sheet, kind, path, can, reload }: { sheet: Sheet; kind: Kind; path: string; can: boolean; reload: () => Promise<void> }) {
  const { unplaced, notice } = sheet;
  // 초안을 다시 만들면 서버의 순서가 섞이므로 이름의 순서로 놓는다.
  const rooms = sheet.rooms.toSorted((a, b) => a.name.localeCompare(b.name, "ko", { numeric: true }));
  const words = WORDS[kind];
  const [size, setSize] = useState(() => sheet.size ?? (Math.max(0, ...rooms.map(({ people }) => people.length)) || words.size));
  const [moving, setMoving] = useState<Child | null>(null);
  const [editing, setEditing] = useState<Room | "new" | null>(null);
  const [removing, setRemoving] = useState<Room | null>(null);
  const [dragged, setDragged] = useState<number | null>(null);
  const { busy, run } = useAction();
  const toast = useToast();
  const nameFor = useNameFor();
  const placeOf = (number: number) => rooms.find(({ people }) => people.some((child) => child.number === number))?.id ?? null;
  const total = unplaced.length + rooms.reduce((sum, { people }) => sum + people.length, 0);
  const byHand = rooms.reduce((sum, { people }) => sum + people.filter((child) => child.by_hand).length, 0);

  const saving = useRef(0);
  const resize = (next: number) => {
    setSize(next);
    clearTimeout(saving.current);
    saving.current = window.setTimeout(
      () =>
        void run(async () => {
          await call("PUT", `${path}/size`, { size: next });
        }),
      SAVE_MS,
    );
  };

  /** byHand가 false이고 방이 없으면 직접 정하기 전의 상태다. 다음 초안에서 다시 배정한다. */
  const move = (child: Child, to: number | null, byHand = true) => {
    const from = placeOf(child.number);
    setMoving(null);
    if (from === to && child.by_hand === byHand) return;
    const put = (room_id: number | null, by_hand: boolean) => call("PUT", `${path}/people/${child.number}`, { room_id, by_hand });
    void run(async () => {
      await put(to, byHand);
      await reload();
      toast({
        text: (
          <>
            <Private>{child.child_name}</Private> 어린이를{" "}
            {to !== null ? `${rooms.find(({ id }) => id === to)!.name}에 배정했습니다.` : byHand ? "배정에서 제외했습니다." : "배정하기 전으로 되돌렸습니다."}
          </>
        ),
        undo: () =>
          void run(async () => {
            await put(from, child.by_hand);
            await reload();
          }),
      });
    });
  };
  const draft = () => {
    clearTimeout(saving.current);
    return run(async () => {
      await post(`${path}/draft`, { size });
      await reload();
      toast({ text: byHand > 0 ? `초안을 다시 만들었습니다. 직접 옮긴 ${byHand}명은 그대로 두었습니다.` : "초안을 만들었습니다. 옮길 아이를 확인해 주세요." });
    });
  };
  const people = (list: Child[], placed = true) =>
    list.map((child) => (
      <Card
        key={child.number}
        child={child}
        placed={placed}
        faded={dragged === child.number}
        label={nameFor(child.child_name ?? "")}
        onMove={can ? () => setMoving(child) : undefined}
        onDrag={(on) => setDragged(on ? child.number : null)}
      />
    ));
  const drop = (to: number | null) => {
    const child = [...unplaced, ...rooms.flatMap((room) => room.people)].find(({ number }) => number === dragged);
    setDragged(null);
    if (child) move(child, to);
  };

  if (total === 0) return <p className="border-y border-line py-6 text-soft">아직 자리가 정해진 아이가 없습니다. 입금 전이라도 신청이 들어오면 나눌 수 있습니다.</p>;
  return (
    <>
      <div className="w-full flex-1 pb-2">
        {notice && (
          <p className="mb-5 flex max-w-208 gap-3 rounded-2xl bg-sun p-4 leading-snug text-sun-ink">
            <Icon name="triangle-alert" className="mt-0.5 size-5.5" />
            <span className="flex-1">{notice}</span>
          </p>
        )}
        {unplaced.length > 0 && (
          <Drop dropping={dragged !== null} onDrop={() => drop(null)} className="mb-5 rounded-3xl p-5 inset-ring inset-ring-line phone:p-4">
            <h2 className="text-lg font-semibold">아직 {words.name}이 없는 아이 {unplaced.length}명</h2>
            <ul className="mt-3 grid grid-cols-[repeat(auto-fill,minmax(13rem,1fr))] gap-2">{people(unplaced, false)}</ul>
          </Drop>
        )}
        {rooms.length === 0 ? (
          <p className="border-y border-line py-6 text-soft">아직 나눈 {words.name}이 없습니다. 아래에서 최대 인원을 정하고 초안을 만들어 주세요.</p>
        ) : (
          <ul className="grid grid-cols-[repeat(auto-fill,minmax(17rem,1fr))] items-start gap-4">
            {rooms.map((room) => (
              <li key={room.id}>
                <Drop dropping={dragged !== null} onDrop={() => drop(room.id)} className="rounded-3xl bg-paper p-4">
                  <div className="flex min-h-11 items-center gap-2">
                    <h2 className="min-w-0 flex-1 text-lg leading-snug font-bold">
                      {room.name}
                      <span className="ml-2 text-base font-medium text-soft">
                        {room.gender && `${GENDERS[room.gender]}, `}
                        {room.people.length}명
                      </span>
                    </h2>
                    {can && <IconButton icon="pencil" label={`${room.name} 수정`} onClick={() => setEditing(room)} />}
                  </div>
                  {room.mixed && (
                    <p className="mb-2">
                      <Chip tone="sun" icon="triangle-alert">
                        남녀가 섞여 있습니다
                      </Chip>
                    </p>
                  )}
                  <ul className="space-y-2">{people(room.people)}</ul>
                  {size > room.people.length && <p className="px-1 pt-3 text-soft">빈자리 {size - room.people.length}</p>}
                  {size < room.people.length && <p className="px-1 pt-3 font-semibold">최대 인원보다 {room.people.length - size}명 많음</p>}
                </Drop>
              </li>
            ))}
          </ul>
        )}
        {can && (
          <Button tone="text" icon="plus" className="mt-3 -ml-1" onClick={() => setEditing("new")}>
            {words.name} 추가
          </Button>
        )}
      </div>
      {can && (
        <Bar title={rooms.length > 0 ? `${words.plural} 다시 나눌까요?` : `${words.plural} 나누어 드립니다`} note={byHand > 0 ? `직접 옮긴 ${byHand}명은 그대로 둡니다.` : words.note}>
          <Stepper label={words.one} value={size} onChange={resize} />
          <Button icon="shuffle" disabled={busy} onClick={draft}>
            {rooms.length > 0 ? "초안 재생성" : "초안 생성"}
          </Button>
        </Bar>
      )}
      {moving && (
        <Dialog title="어디로 옮길까요?" onClose={() => setMoving(null)}>
          <p className="mb-3">
            <b className="font-semibold">
              <Private>{moving.child_name}</Private>
            </b>{" "}
            <span className="text-soft">{aboutOf(moving)}</span>
          </p>
          <ul className="space-y-2">
            {rooms.map((room) => {
              const here = placeOf(moving.number) === room.id;
              return (
                <li key={room.id}>
                  <Place disabled={here || busy} onClick={() => move(moving, room.id)} name={room.name}>
                    {here ? "지금 있는 곳" : `${room.gender ? `${GENDERS[room.gender]}, ` : ""}${room.people.length}명, ${size > room.people.length ? `빈자리 ${size - room.people.length}` : "빈자리 없음"}`}
                  </Place>
                </li>
              );
            })}
            {placeOf(moving.number) !== null && (
              <li>
                <Place disabled={busy} onClick={() => move(moving, null)} name="배정에서 제외">
                  초안을 다시 만들어도 넣지 않습니다
                </Place>
              </li>
            )}
            {moving.by_hand && (
              <li>
                <Place disabled={busy} onClick={() => move(moving, null, false)} name="배정 전 상태">
                  다음 초안에서 다시 배정합니다
                </Place>
              </li>
            )}
          </ul>
          <Actions>
            <Button tone="plain" onClick={() => setMoving(null)}>
              닫기
            </Button>
          </Actions>
        </Dialog>
      )}
      {editing && (
        <Dialog title={editing === "new" ? `${words.name} 추가` : `${editing.name} 수정`} onClose={() => setEditing(null)}>
          <EditRoom
            kind={kind}
            before={editing === "new" ? null : editing}
            onClose={() => setEditing(null)}
            onRemove={() => {
              setRemoving(editing as Room);
              setEditing(null);
            }}
            onSave={async (body) => {
              await (editing === "new" ? post(path, body) : call("PUT", `${path}/${editing.id}`, body));
              await reload();
              setEditing(null);
              toast({ text: `${words.plural} 저장했습니다.` });
            }}
          />
        </Dialog>
      )}
      {removing && (
        <Confirm
          title={`${removing.name} 삭제`}
          action="삭제"
          onClose={() => setRemoving(null)}
          onConfirm={async () => {
            await call("DELETE", `${path}/${removing.id}`);
            await reload();
            setRemoving(null);
            toast({ text: `${words.plural} 삭제했습니다.` });
          }}
        >
          <p>{removing.people.length > 0 ? `이곳에 있던 ${removing.people.length}명은 배정하지 않은 아이로 돌아갑니다.` : "비어 있어 다른 배정은 바뀌지 않습니다."}</p>
        </Confirm>
      )}
    </>
  );
}

const aboutOf = ({ grade, gender }: Child) => [grade !== null && `${grade}학년`, gender && GENDERS[gender]].filter(Boolean).join(", ");

/** 끌어서 옮길 수 있고, 휴대폰에서는 '이동'을 누른다. */
const Card = ({ child, placed, faded, label, onMove, onDrag }: { child: Child; placed: boolean; faded: boolean; label: string; onMove?: () => void; onDrag: (on: boolean) => void }) => (
  <li
    draggable={onMove !== undefined}
    onDragStart={(event) => {
      event.dataTransfer.effectAllowed = "move";
      // 글자가 없으면 파이어폭스는 끌기를 시작하지 않는다. 이름은 다른 앱으로 넘어갈 수 있어 넣지 않는다.
      event.dataTransfer.setData("text/plain", `${child.number}`);
      onDrag(true);
    }}
    onDragEnd={() => onDrag(false)}
    className={`flex min-h-13 items-center gap-2 rounded-2xl bg-white py-1 pr-1 pl-3.5 leading-snug shadow-[0_0_0_1px_var(--color-line)] ${onMove ? "cursor-grab" : ""} ${faded ? "opacity-50" : ""}`}
  >
    <span className="min-w-0 flex-1">
      <b className="font-semibold">{child.child_name ? <Private>{child.child_name}</Private> : "삭제한 이름"}</b>
      <span className="block text-base text-soft">
        {aboutOf(child)}
        {child.by_hand && (placed ? ", 직접 옮김" : ", 배정에서 제외함")}
      </span>
    </span>
    {onMove && (
      <Button tone="text" aria-label={`${label} 이동`} onClick={onMove}>
        이동
      </Button>
    )}
  </li>
);

/** 끌어 온 아이를 놓는 자리. */
function Drop({ dropping, onDrop, className, children }: { dropping: boolean; onDrop: () => void; className: string; children: ReactNode }) {
  const [over, setOver] = useState(false);
  return (
    <div
      className={`${className} ${dropping ? "outline-2 outline-offset-2 outline-dashed" : ""} ${over && dropping ? "outline-button" : "outline-rim"}`}
      onDragOver={(event) => {
        if (!dropping) return;
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => {
        event.preventDefault();
        setOver(false);
        onDrop();
      }}
    >
      {children}
    </div>
  );
}

const Place = ({ name, children, ...rest }: { name: string; children: ReactNode } & React.ButtonHTMLAttributes<HTMLButtonElement>) => (
  <button type="button" className="press flex min-h-14 w-full flex-wrap items-center gap-x-3 rounded-2xl px-4 py-2 text-left leading-snug inset-ring inset-ring-rim hover:bg-leaf" {...rest}>
    <b className="font-semibold">{name}</b>
    <span className="text-soft">{children}</span>
  </button>
);

function Stepper({ label, value, onChange }: { label: string; value: number; onChange: (value: number) => void }) {
  return (
    <div role="group" aria-label={label} className="flex items-center rounded-xl inset-ring inset-ring-rim">
      <IconButton icon="minus" label="한 명 적게" disabled={value <= 2} onClick={() => onChange(value - 1)} />
      <span aria-live="polite" className="min-w-16 flex-1 text-center font-semibold tabular-nums">
        <span className="sr-only">{label} </span>
        {value}명씩
      </span>
      <IconButton icon="plus" label="한 명 많게" disabled={value >= 100} onClick={() => onChange(value + 1)} />
    </div>
  );
}

function EditRoom({
  kind,
  before,
  onSave,
  onRemove,
  onClose,
}: {
  kind: Kind;
  before: Room | null;
  onSave: (body: { name: string; gender: Gender | null }) => Promise<void>;
  onRemove: () => void;
  onClose: () => void;
}) {
  const [name, setName] = useState(before?.name ?? "");
  const [gender, setGender] = useState<Gender | "">(before?.gender ?? "");
  const { busy, problem, submit } = useAttempt();
  return (
    <form onSubmit={submit(() => onSave({ name: name.trim(), gender: gender || null }))}>
      <Field label="이름" placeholder={kind === "room" ? "예: 201호" : "예: 사랑조"} required maxLength={20} autoComplete="off" value={name} onChange={(event) => setName(event.target.value)} />
      {kind === "room" && (
        <div className="mt-4">
          <Choices
            label="함께 쓰는 아이"
            options={[
              { value: "남", label: "남자" },
              { value: "여", label: "여자" },
              { value: "", label: "정하지 않음" },
            ]}
            value={gender}
            onChange={setGender}
          />
        </div>
      )}
      <Problem>{problem}</Problem>
      <Actions>
        {before && (
          <Button tone="text" icon="trash-2" className="mr-auto text-danger" onClick={onRemove}>
            삭제
          </Button>
        )}
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy}>
          저장
        </Button>
      </Actions>
    </form>
  );
}
