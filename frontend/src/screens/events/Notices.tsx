import { useState } from "react";
import { call, post } from "../../api";
import { useCopy } from "../../copy";
import { Bar, Button, LinkButton, Loaded, Problem, momentOf, shortDate, useAttempt, useLoad, useToast } from "../../ui";
import { Chip } from "../orders/order";
import type { Signup } from "./event";

type Moment = "received" | "paid" | "unpaid" | "week" | "eve" | "after" | "seat";
interface Notice {
  moment: Moment;
  name: string;
  receivers: string;
  /** 날짜가 정해진 공지에만 있다. */
  sends_on: string | null;
  /** 행사마다 고치는 문구. */
  text: string;
  /** 보호자가 받는 전체 글. */
  preview: string;
  /** 한 가정에만 보내는 공지에는 없다. */
  group_text: string | null;
}
interface Sheet {
  approved_at: string | null;
  approved_by: string | null;
  notices: Notice[];
  warning?: string | null;
}

/** 공지 일곱 개를 보내는 순서대로. 문구를 확인하고 한 번에 승인한다. */
export function Notices({ signup, refresh }: { signup: Signup; refresh: () => Promise<void> }) {
  const path = `/events/${signup.id}/notices`;
  const [load, reload] = useLoad<Sheet>(path);
  return (
    <Loaded load={load} retry={reload}>
      {(sheet) => (
        // 저장하면 새로 읽은 문구에서 다시 시작한다.
        <Book
          key={sheet.notices.map(({ text }) => text).join("\n")}
          sheet={sheet}
          path={path}
          signup={signup}
          refresh={async () => {
            await Promise.all([reload(), refresh()]);
          }}
        />
      )}
    </Loaded>
  );
}

function Book({ sheet, path, signup, refresh }: { sheet: Sheet; path: string; signup: Signup; refresh: () => Promise<void> }) {
  const { notices, approved_at, approved_by } = sheet;
  const [texts, setTexts] = useState(() => Object.fromEntries(notices.map(({ moment, text }) => [moment, text])) as Record<Moment, string>);
  const [editing, setEditing] = useState<Moment | null>(null);
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();
  const { can_edit, gathering, supplies } = signup;
  const dirty = notices.some(({ moment, text }) => texts[moment] !== text);
  /** 이 행사에서는 보낼 사람이 없는 공지. */
  const unused = (moment: Moment) => {
    if (signup.price === 0 && (moment === "received" || moment === "unpaid")) return "참가비가 없어 보내지 않습니다";
    if (signup.capacity === null && moment === "seat") return "정원이 없어 보내지 않습니다";
    return null;
  };
  const save = () =>
    attempt(async () => {
      const { warning } = await call<Sheet>("PUT", path, texts);
      await refresh();
      toast({ text: warning ?? (approved_at ? "저장했습니다. 문구가 바뀌어 다시 승인해야 발송됩니다." : "문구를 저장했습니다.") });
    });
  const approve = () =>
    attempt(async () => {
      await post(`${path}/approve`, texts);
      await refresh();
      toast({ text: "공지를 승인했습니다. 정해진 때에 보낼 편지함으로 들어갑니다." });
    });

  return (
    <>
      <div className="w-full max-w-184 flex-1 pb-2">
        <p className="mb-6 text-soft">카톡으로 보내는 공지입니다. 흰 말풍선이 보호자가 받는 글이고, 옅은 초록 부분만 행사에 맞게 고칠 수 있습니다.</p>
        <ol className="space-y-8">
          {notices.map(({ moment, name, receivers, sends_on, text, preview, group_text }, at) => (
            <li key={moment} className="grid grid-cols-[2.75rem_1fr] gap-x-3 phone:grid-cols-1">
              <span aria-hidden className="grid size-11 place-items-center rounded-full bg-leaf text-lg font-bold text-button phone:hidden">
                {at + 1}
              </span>
              <div className="min-w-0">
                <div className="flex min-h-11 flex-wrap items-center gap-x-3 gap-y-1 leading-snug">
                  <h2 className="text-xl font-bold tracking-tight">{name}</h2>
                  <span className="text-soft">
                    {sends_on && `${shortDate(sends_on)}, `}
                    {receivers}
                  </span>
                  {unused(moment) && <Chip tone="plain">{unused(moment)}</Chip>}
                </div>
                <Bubble preview={preview} before={text} after={texts[moment]} />
                {editing === moment && (
                  <label className="mt-3 block">
                    <span className="font-semibold">행사 문구</span>
                    <textarea
                      autoFocus
                      rows={3}
                      maxLength={300}
                      className="field mt-1 leading-relaxed"
                      value={texts[moment]}
                      onChange={(event) => setTexts({ ...texts, [moment]: event.target.value })}
                    />
                  </label>
                )}
                <div className="mt-1 -ml-3 flex flex-wrap">
                  {can_edit && (
                    <Button tone="text" icon={editing === moment ? "check" : "pencil"} onClick={() => setEditing(editing === moment ? null : moment)}>
                      {editing === moment ? "입력 완료" : "문구 수정"}
                    </Button>
                  )}
                  {group_text && <CopyGroup text={group_text} disabled={texts[moment] !== text} />}
                </div>
              </div>
            </li>
          ))}
        </ol>
      </div>
      {/* 적는 동안에는 승인 버튼이 글칸을 가리지 않는다. */}
      {!can_edit || (editing && !dirty) ? null : dirty ? (
        <Bar
          title="아직 저장하지 않은 문구가 있습니다"
          note={
            <>
              {approved_at ? "저장하면 승인이 해제되어 다시 승인해야 합니다." : "저장한 뒤에 승인할 수 있습니다."}
              <Problem>{problem}</Problem>
            </>
          }
        >
          <Button tone="plain" onClick={() => setTexts(Object.fromEntries(notices.map(({ moment, text }) => [moment, text])) as Record<Moment, string>)}>
            취소
          </Button>
          <Button icon="check" disabled={busy} onClick={save}>
            문구 저장
          </Button>
        </Bar>
      ) : approved_at ? (
        <Bar
          title={`${approved_by} 선생님이 승인했습니다`}
          note={`${momentOf(approved_at)}. 문구, 일정, 참가비, 준비물이 바뀌면 다시 승인해야 합니다.`}
        >
          <LinkButton icon="send" href="#/orders/letters">
            보낼 편지함
          </LinkButton>
        </Bar>
      ) : !(gathering && supplies) ? (
        <Bar title="모이는 시간과 준비물이 비어 있습니다" note="신청 양식에 적으면 공지에 들어가고, 그다음에 승인할 수 있습니다.">
          <LinkButton tone="solid" icon="pencil" href={`#/events/${signup.id}/form`}>
            신청 양식 수정
          </LinkButton>
        </Bar>
      ) : (
        <Bar
          title="공지 일곱 개를 모두 확인하셨나요?"
          note={
            <>
              승인하면 정해진 때에 보낼 편지함으로 들어갑니다.
              <Problem>{problem}</Problem>
            </>
          }
        >
          <Button icon="circle-check" disabled={busy} onClick={approve}>
            공지 승인
          </Button>
        </Bar>
      )}
    </>
  );
}

/** 보호자가 받는 글. 고칠 수 있는 문구는 언제나 글의 끝에 있지만, 교회가 양식을 바꾸면 다른 곳에 올 수 있다. */
function Bubble({ preview, before, after }: { preview: string; before: string; after: string }) {
  const at = preview.lastIndexOf(before);
  const [head, tail] = at < 0 ? [preview, ""] : [preview.slice(0, at), preview.slice(at + before.length)];
  return (
    <div className="mt-2 rounded-2xl bg-paper p-4">
      <p className="w-fit max-w-full rounded-2xl rounded-tl-sm bg-white p-4 leading-relaxed whitespace-pre-line shadow-[0_0_0_1px_var(--color-line)]">
        {head}
        {at >= 0 && <span className="rounded bg-leaf-deep box-decoration-clone px-1">{after}</span>}
        {tail}
      </p>
    </div>
  );
}

function CopyGroup({ text, disabled }: { text: string; disabled: boolean }) {
  const copy = useCopy();
  return (
    <Button tone="text" icon="copy" disabled={disabled} title={disabled ? "저장한 뒤에 복사할 수 있습니다" : undefined} onClick={() => copy(text, "단톡방 문구를")}>
      단톡방 문구 복사
    </Button>
  );
}
