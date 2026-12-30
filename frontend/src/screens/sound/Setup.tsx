import { useState } from "react";
import { call, post } from "../../api";
import { Icon } from "../../icons";
import { IconButton } from "../../Stage";
import {
  Actions, Button, Confirm, Dialog, Field, LinkButton, Problem, Section, monthDay, plainDate, todayInKorea, useAction, useAttempt, useToast,
} from "../../ui";
import { type Channel, LOUDNESS_HINT, type Scene, type SoundInfo, db, loudness } from "./sound";

type Open = "backup" | "restored" | "scenes" | "channel" | Channel;

interface Props {
  sound: SoundInfo;
  reload: () => Promise<void>;
}

/** 예배 전에 미리 끝내는 것: 백업 기록, 장면, 채널, 콘솔의 자동 믹스. */
export function Setup({ sound, reload }: Props) {
  const { backup, scenes, channels, guides, stages, can_edit } = sound;
  const [open, setOpen] = useState<Open | null>(null);
  const [removing, setRemoving] = useState<Channel | null>(null);
  const toast = useToast();
  const { busy, run } = useAction();
  const close = () => setOpen(null);
  const saved = async (text: string) => {
    await reload();
    close();
    toast({ text });
  };
  const saveScenes = async (next: Row[]) => {
    const before = scenes.map(({ part, name }) => ({ part, name }));
    await call("PUT", "/sound/scenes", { scenes: next });
    await reload();
    close();
    toast({
      text: "예배 장면을 저장했습니다.",
      undo: () =>
        void run(async () => {
          await call("PUT", "/sound/scenes", { scenes: before });
          await reload();
        }),
    });
  };
  // 채운 버튼은 지금 해야 하는 것 하나에만 쓴다.
  const next = scenes.length === 0 ? "scenes" : backup === null ? "backup" : null;
  return (
    <>
      <div className="mb-5 flex flex-wrap items-center gap-x-3 gap-y-1">
        <LinkButton tone="text" icon="chevron-left" href="#/sound" className="-ml-3">
          예배 화면
        </LinkButton>
        <h2 className="text-[1.625rem] leading-tight font-bold tracking-tight">음향 준비와 안내</h2>
      </div>

      <Section
        title="콘솔 설정 백업"
        icon="database"
        action={
          can_edit && (
            <Button tone={next === "backup" ? "solid" : "plain"} icon="plus" onClick={() => setOpen("backup")}>
              백업 기록
            </Button>
          )
        }
      >
        {backup ? (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-y border-line py-3 leading-snug">
            <p className="min-w-52 flex-1">
              <b className="block font-semibold">{plainDate(backup.made_on)} 백업</b>
              <span className="text-soft">
                {backup.kept_at}에 보관, {backup.teacher} 선생님
              </span>
            </p>
            {backup.restored_on ? (
              <span className="flex items-center gap-1.5">
                <Icon name="circle-check" className="size-5 text-button" />
                {monthDay(backup.restored_on)} 복구 확인
              </span>
            ) : (
              <>
                <span className="rounded-full bg-sun px-3 text-base leading-8 font-medium text-sun-ink">복구해 본 기록 없음</span>
                {can_edit && (
                  <Button tone="plain" onClick={() => setOpen("restored")}>
                    복구 확인 기록
                  </Button>
                )}
              </>
            )}
          </div>
        ) : (
          <p className="flex items-start gap-3 rounded-2xl bg-sun p-4 leading-snug text-sun-ink">
            <Icon name="triangle-alert" className="size-5.5" />
            아직 백업 기록이 없습니다. 콘솔에서 설정을 저장한 뒤 날짜와 보관한 곳을 적어 주세요. 기록이 있어야 볼륨 조절을 승인할 수 있습니다.
          </p>
        )}
      </Section>

      <Section
        title="예배 장면"
        icon="list-checks"
        action={
          can_edit && (
            <Button tone={next === "scenes" ? "solid" : "plain"} icon="pencil" onClick={() => setOpen("scenes")}>
              {scenes.length === 0 ? "장면 등록" : "장면 수정"}
            </Button>
          )
        }
      >
        {scenes.length === 0 ? (
          <p className="border-y border-line py-5 text-soft">예배 순서마다 쓸 콘솔 장면의 이름을 적어 두면, 예배 중에 다음 장면을 알려 드립니다.</p>
        ) : (
          <ol className="divide-y divide-line border-y border-line">
            {scenes.map((scene) => (
              <li key={scene.place} className="flex min-h-12 flex-wrap items-center gap-x-4 py-1.5">
                <span className="w-6 text-right text-soft tabular-nums">{scene.place}</span>
                <b className="min-w-32 font-semibold">{scene.part}</b>
                <span>{scene.name}</span>
              </li>
            ))}
          </ol>
        )}
      </Section>

      <Section
        title="채널과 목표 크기"
        icon="sliders-horizontal"
        action={
          can_edit && (
            <Button tone="plain" icon="plus" onClick={() => setOpen("channel")}>
              채널 추가
            </Button>
          )
        }
      >
        <p className="mb-2 text-soft">말하는 마이크만 등록합니다. 목표 크기는 음향 담당자가 예배가 없는 날 소리를 들으며 정합니다.</p>
        {channels.length > 0 && (
          <ul className="divide-y divide-line border-y border-line">
            {channels.map((channel) => (
              <li key={channel.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2 leading-snug">
                <span className="min-w-44 flex-1">
                  <b className="font-semibold">
                    <span className="mr-2 font-normal text-soft">{channel.number}번</span>
                    {channel.name}
                  </b>
                  <span className="block text-soft">목표 {channel.target_db === null ? "없음" : db(channel.target_db)}</span>
                </span>
                {can_edit && (
                  <span className="flex gap-1">
                    <Button tone="text" icon="pencil" onClick={() => setOpen(channel)}>
                      수정
                    </Button>
                    <Button tone="text" icon="trash-2" onClick={() => setRemoving(channel)}>
                      삭제
                    </Button>
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}
      </Section>

      <Section title="콘솔의 자동 믹스" icon="book-open">
        <p className="mb-2 text-soft">말하는 마이크는 키우고 쉬는 마이크는 줄이는 콘솔의 기능입니다. 콘솔에서 직접 설정합니다. 공식 안내를 확인한 기종만 적었습니다.</p>
        <ul className="space-y-3">
          {guides.map((guide) => (
            <li key={guide.console} className="card px-5 py-4 leading-snug">
              <div className="flex flex-wrap items-center gap-2">
                <b className="mr-auto text-lg font-semibold">{guide.console}</b>
                <LinkButton href={guide.url} icon="external-link">
                  공식 안내
                </LinkButton>
              </div>
              <ol className="mt-1.5 list-decimal space-y-1 pl-6">
                {guide.steps.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ol>
              <p className="mt-2 text-soft">{guide.caution}</p>
            </li>
          ))}
        </ul>
      </Section>

      <Section title="사용할 수 있는 단계" icon="footprints">
        <ol className="divide-y divide-line border-y border-line">
          {stages.map((stage) => (
            <li key={stage.stage} className="flex min-h-14 flex-wrap items-center gap-x-4 gap-y-1 py-2 leading-snug">
              <span className="min-w-52 flex-1">
                <b className="font-semibold">
                  {stage.stage}단계 {stage.name}
                </b>
                <span className="block text-soft">{stage.note}</span>
              </span>
              <span className={`inline-flex items-center gap-1.5 rounded-full px-3 text-base leading-8 font-medium ${stage.available ? "bg-leaf" : "bg-line"}`}>
                <Icon name={stage.available ? "circle-check" : "lock"} className="size-4.5" />
                {stage.available ? "사용 가능" : "사용할 수 없음"}
              </span>
            </li>
          ))}
        </ol>
        <p className="mt-2 text-soft">실제 콘솔로 확인하지 않은 기능입니다. 예배가 없는 날 먼저 시험합니다.</p>
      </Section>

      {open === "backup" && (
        <Dialog title="백업 기록" onClose={close}>
          <BackupForm onSaved={() => saved("백업을 기록했습니다.")} onClose={close} />
        </Dialog>
      )}
      {open === "restored" && backup && (
        <Dialog title="복구 확인 기록" onClose={close}>
          <RestoredForm backup={backup} onSaved={() => saved("복구 확인을 기록했습니다.")} onClose={close} />
        </Dialog>
      )}
      {open === "scenes" && (
        <Dialog wide title="예배 장면" onClose={close}>
          <ScenesForm scenes={scenes} onSave={saveScenes} onClose={close} />
        </Dialog>
      )}
      {(open === "channel" || typeof open === "object") && open && (
        <Dialog title={open === "channel" ? "채널 추가" : `${open.number}번 채널 수정`} onClose={close}>
          <ChannelForm channel={open === "channel" ? null : open} onSaved={() => saved("채널을 저장했습니다.")} onClose={close} />
        </Dialog>
      )}
      {removing && (
        <Confirm
          title={`${removing.name} 삭제`}
          action="삭제"
          onClose={() => setRemoving(null)}
          onConfirm={async () => {
            await call("DELETE", `/sound/channels/${removing.id}`);
            await reload();
            setRemoving(null);
            toast({ text: "채널을 삭제했습니다." });
          }}
        >
          <p>이 채널의 볼륨은 더 제안하지 않습니다. 콘솔의 설정은 바뀌지 않습니다.</p>
        </Confirm>
      )}
      {busy && <span role="status" className="sr-only">저장하는 중</span>}
    </>
  );
}

interface FormProps {
  onSaved: () => Promise<void>;
  onClose: () => void;
}

const Buttons = ({ busy, onClose }: { busy: boolean; onClose: () => void }) => (
  <Actions>
    <Button tone="plain" onClick={onClose}>
      취소
    </Button>
    <Button type="submit" icon="check" disabled={busy}>
      저장
    </Button>
  </Actions>
);

function BackupForm({ onSaved, onClose }: FormProps) {
  const [day, setDay] = useState(todayInKorea);
  const [place, setPlace] = useState("");
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        await post("/sound/backups", { made_on: day, kept_at: place });
        await onSaved();
      })}
    >
      <p>앱이 콘솔을 백업하지는 않습니다. 콘솔에서 저장한 것을 여기에 적어 둡니다.</p>
      <Field label="백업한 날" type="date" required max={todayInKorea()} value={day} onChange={(event) => setDay(event.target.value)} />
      <Field label="보관한 곳" required maxLength={40} placeholder="예: 방송실 USB" value={place} onChange={(event) => setPlace(event.target.value)} />
      <Problem>{problem}</Problem>
      <Buttons busy={busy} onClose={onClose} />
    </form>
  );
}

function RestoredForm({ backup, onSaved, onClose }: FormProps & { backup: NonNullable<SoundInfo["backup"]> }) {
  const [day, setDay] = useState(todayInKorea);
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        await post(`/sound/backups/${backup.id}/restored`, { restored_on: day });
        await onSaved();
      })}
    >
      <p>{plainDate(backup.made_on)} 백업을 콘솔에 다시 불러와 소리가 그대로인지 확인한 날을 적습니다.</p>
      <Field label="확인한 날" type="date" required min={backup.made_on} max={todayInKorea()} value={day} onChange={(event) => setDay(event.target.value)} />
      <Problem>{problem}</Problem>
      <Buttons busy={busy} onClose={onClose} />
    </form>
  );
}

function ChannelForm({ channel, onSaved, onClose }: FormProps & { channel: Channel | null }) {
  const [number, setNumber] = useState(channel ? `${channel.number}` : "");
  const [name, setName] = useState(channel?.name ?? "");
  const [target, setTarget] = useState(channel?.target_db != null ? `${Math.abs(channel.target_db)}` : "");
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        const body = { name, target_db: loudness(target) };
        await (channel ? call("PUT", `/sound/channels/${channel.id}`, body) : post("/sound/channels", { ...body, number: Number(number) }));
        await onSaved();
      })}
    >
      {!channel && (
        <Field label="콘솔의 채널 번호" type="number" inputMode="numeric" required min={1} max={128} value={number} onChange={(event) => setNumber(event.target.value)} />
      )}
      <Field label="마이크 이름" required maxLength={40} placeholder="예: 설교 마이크" value={name} onChange={(event) => setName(event.target.value)} />
      <Field
        label="목표 크기 (dB, 선택)"
        hint={`${LOUDNESS_HINT} 예: 24는 −24dB. 비워 두면 제안하지 않습니다.`}
        inputMode="decimal"
        pattern="[−\-]?[0-9]{1,3}(\.[0-9])?"
        title="숫자로 적어 주세요. 예: 24"
        value={target}
        onChange={(event) => setTarget(event.target.value)}
      />
      <Problem>{problem}</Problem>
      <Buttons busy={busy} onClose={onClose} />
    </form>
  );
}

type Row = Pick<Scene, "part" | "name">;

function ScenesForm({ scenes, onSave, onClose }: { scenes: Scene[]; onSave: (next: Row[]) => Promise<void>; onClose: () => void }) {
  const [rows, setRows] = useState<Row[]>(() => (scenes.length > 0 ? scenes.map(({ part, name }) => ({ part, name })) : [{ part: "", name: "" }]));
  const { busy, problem, submit } = useAttempt();
  const change = (at: number, part: Partial<Row>) => setRows(rows.map((row, index) => (index === at ? { ...row, ...part } : row)));
  const move = (at: number, by: number) => {
    const next = [...rows];
    [next[at], next[at + by]] = [next[at + by]!, next[at]!];
    setRows(next);
  };
  return (
    <form onSubmit={submit(() => onSave(rows))}>
      <p>예배 순서대로 적습니다. 장면 이름은 콘솔에 저장한 이름과 똑같이 적습니다.</p>
      <ol className="mt-4 space-y-3">
        {rows.map((row, at) => (
          <li key={at} className="flex flex-wrap items-center gap-2 rounded-2xl bg-paper p-3">
            <input aria-label={`${at + 1}번째 예배 순서`} required maxLength={40} placeholder="예배 순서, 예: 설교" className="field min-w-40 flex-1" value={row.part} onChange={(event) => change(at, { part: event.target.value })} />
            <input aria-label={`${at + 1}번째 장면 이름`} required maxLength={40} placeholder="콘솔 장면, 예: 설교 마이크" className="field min-w-40 flex-1" value={row.name} onChange={(event) => change(at, { name: event.target.value })} />
            <span className="ml-auto flex">
              <IconButton icon="arrow-up" label="위로 이동" disabled={at === 0} onClick={() => move(at, -1)} />
              <IconButton icon="arrow-down" label="아래로 이동" disabled={at === rows.length - 1} onClick={() => move(at, 1)} />
              <IconButton icon="trash-2" label="장면 삭제" onClick={() => setRows(rows.filter((_, index) => index !== at))} />
            </span>
          </li>
        ))}
      </ol>
      <Button tone="plain" icon="plus" className="mt-3" disabled={rows.length >= 40} onClick={() => setRows([...rows, { part: "", name: "" }])}>
        장면 추가
      </Button>
      <Problem>{problem}</Problem>
      <Buttons busy={busy} onClose={onClose} />
    </form>
  );
}
