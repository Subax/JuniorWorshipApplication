import { useState } from "react";

/** 자리 번호가 서버에 저장되므로 순서를 바꾸면 기존 비밀번호가 달라진다. */
const PICTURES = [
  ["🐶", "강아지"],
  ["🐱", "고양이"],
  ["🐰", "토끼"],
  ["🍎", "사과"],
  ["🍌", "바나나"],
  ["🍇", "포도"],
  ["🚗", "자동차"],
  ["⚽", "축구공"],
  ["🌈", "무지개"],
] as const;

const LENGTH = 3;

/** 그림 세 개를 순서대로 누르면 onPicked를 한 번 부른다. */
export function PicturePad({ disabled, onPicked }: { disabled: boolean; onPicked: (pictures: number[]) => void }) {
  const [picked, setPicked] = useState<number[]>([]);
  const tap = (picture: number) => {
    const next = [...picked, picture];
    if (next.length < LENGTH) return setPicked(next);
    setPicked([]);
    onPicked(next);
  };
  return (
    <div className="mx-auto w-full max-w-md">
      <p className="mb-4 flex justify-center gap-3" role="img" aria-label={`${LENGTH}개 중 ${picked.length}개 눌렀어요`}>
        {Array.from({ length: LENGTH }, (_, slot) => (
          <span key={slot} className={`size-6 rounded-full border-2 border-ink ${slot < picked.length ? "bg-ink" : "bg-white"}`} />
        ))}
      </p>
      <div className="grid grid-cols-3 gap-3">
        {PICTURES.map(([emoji, name], picture) => (
          <button
            key={name}
            type="button"
            disabled={disabled}
            className="press flex min-h-24 flex-col items-center justify-center rounded-3xl border-2 border-line bg-white text-lg font-bold"
            onClick={() => tap(picture)}
          >
            <span aria-hidden className="text-5xl leading-tight">
              {emoji}
            </span>
            {name}
          </button>
        ))}
      </div>
    </div>
  );
}
