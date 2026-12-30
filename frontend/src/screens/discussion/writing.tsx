import { type ReactNode, useState } from "react";
import { Icon } from "../../icons";
import { Private } from "../../privacy";
import { Button, Dock, useAttempt } from "../../ui";

const MOST = 200;

/** 글에 이름이 있다는 서버의 안내. 콜론 뒤의 이름은 '이름 가림'을 따른다. */
const Named = ({ text }: { text: string }) => {
  const at = text.lastIndexOf(": ");
  if (at < 0) return text;
  return (
    <>
      {text.slice(0, at)}:{" "}
      <Private>
        <b className="font-bold">{text.slice(at + 2)}</b>
      </Private>
    </>
  );
};

/** 저장하지 못한 이유. 적은 글은 칸에 그대로 있다. */
export const Trouble = ({ children }: { children: string | null }) =>
  children && (
    <p role="alert" className="flex w-full items-start gap-2 font-semibold text-danger">
      <Icon name="shield-alert" className="mt-1 size-5" />
      <span className="min-w-0 flex-1">
        <Named text={children} />
      </span>
    </p>
  );

/** 저장은 했지만 이름일 수 있는 낱말이 있을 때. 읽고 누를 때까지 남는다. */
export const Warning = ({ text, onClose }: { text: string | null; onClose: () => void }) =>
  text && (
    <div role="status" className="mb-4 flex max-w-208 flex-wrap items-center gap-x-3 gap-y-1 rounded-2xl bg-sun py-2 pr-2 pl-4 text-sun-ink">
      <Icon name="triangle-alert" className="size-5" />
      <p className="min-w-48 flex-1 leading-snug font-medium">
        등록했습니다. <Named text={text} />
        <span className="block">아이 이름이면 글을 고쳐 주세요.</span>
      </p>
      <button type="button" className="press min-h-11 rounded-xl px-3.5 font-semibold hover:bg-white/60" onClick={onClose}>
        확인
      </button>
    </div>
  );

/** 여러 줄로 늘어나는 입력칸. 엔터는 등록이고, 한글을 조합하는 중의 엔터는 넘긴다. */
export function TextBox({ onEnter, className = "", ...rest }: { onEnter?: () => void } & React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      rows={1}
      maxLength={MOST}
      className={`field-sizing-content max-h-40 resize-none ${className}`}
      onKeyDown={(event) => {
        if (!onEnter || event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing || event.keyCode === 229) return;
        event.preventDefault();
        onEnter();
      }}
      {...rest}
    />
  );
}

/** 화면 아래의 입력 줄. 등록에 성공했을 때만 적은 글을 비운다. */
export function Composer({
  label,
  placeholder,
  value,
  onChange,
  onSend,
  children,
}: {
  label: string;
  placeholder: string;
  value: string;
  onChange: (text: string) => void;
  onSend: (text: string) => Promise<void>;
  /** 등록 옆에 놓는 버튼. 적은 글을 함께 처리할 수 있도록 같은 보내기를 받는다. */
  children?: (tools: { busy: boolean; attempt: (work: () => Promise<void>) => Promise<void> }) => ReactNode;
}) {
  const { busy, problem, attempt } = useAttempt();
  const text = value.trim();
  const send = () => {
    if (text && !busy) void attempt(() => onSend(text));
  };
  return (
    <Dock>
      <Trouble>{problem}</Trouble>
      <TextBox
        aria-label={label}
        placeholder={placeholder}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onEnter={send}
        readOnly={busy}
        className="min-h-11 min-w-40 flex-1 bg-transparent py-2 outline-none placeholder:text-soft placeholder:opacity-100 phone:w-full phone:flex-none"
      />
      <div className="flex gap-2 phone:w-full phone:*:flex-1">
        {children?.({ busy, attempt })}
        <Button disabled={busy || !text} onClick={send}>
          등록
        </Button>
      </div>
    </Dock>
  );
}

/** 적던 중에 단계가 넘어가서 등록하지 못한 글. 지우라고 할 때까지 보여 준다. of와 stage는 useKept에 넣은 주소의 앞부분이다. */
export function Leftovers({ of, stage, saved }: { of: string; stage: number; saved: string[] }) {
  const [, redraw] = useState(0);
  const left = Object.keys(sessionStorage)
    .filter((key) => key.startsWith(`kept/${of}/`) && Number(key.split("/")[3]) < stage)
    .map((key) => ({ key, text: JSON.parse(sessionStorage.getItem(key)!) as unknown }))
    .filter((each): each is { key: string; text: string } => typeof each.text === "string" && each.text.trim() !== "" && !saved.includes(each.text));
  if (left.length === 0) return null;
  return (
    <section className="mb-5 max-w-208 rounded-2xl bg-sun py-3 pr-2 pl-4 text-sun-ink">
      <h3 className="flex items-center gap-2 font-semibold">
        <Icon name="triangle-alert" className="size-5" />
        단계가 넘어가서 등록하지 못한 글이 있습니다
      </h3>
      {left.map(({ key, text }) => (
        <div key={key} className="flex flex-wrap items-center gap-x-3">
          <p className="min-w-48 flex-1 py-1 text-ink">{text}</p>
          <button
            type="button"
            className="press min-h-11 rounded-xl px-3.5 font-semibold hover:bg-white/60"
            onClick={() => {
              sessionStorage.removeItem(key);
              redraw((n) => n + 1);
            }}
          >
            글 삭제
          </button>
        </div>
      ))}
    </section>
  );
}
