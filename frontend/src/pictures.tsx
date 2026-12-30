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

export const PICTURES_NEEDED = 3;

/** 그림을 누를 때마다 지금까지 고른 그림을 알려 준다. 고른 그림은 부르는 쪽에서 보관한다. */
export function PicturePad({ disabled, picked, onPick }: { disabled: boolean; picked: number[]; onPick: (pictures: number[]) => void }) {
  return (
    <div className="mx-auto w-full max-w-152">
      <p className="mb-4 flex justify-center gap-3" role="img" aria-label={`${PICTURES_NEEDED}개 중 ${picked.length}개 눌렀어요`}>
        {Array.from({ length: PICTURES_NEEDED }, (_, slot) => (
          <span key={slot} className={`size-6 rounded-full border-2 border-ink ${slot < picked.length ? "bg-ink" : "bg-white"}`} />
        ))}
      </p>
      <div className="grid grid-cols-3 gap-3">
        {PICTURES.map(([emoji, name], picture) => (
          <button
            key={name}
            type="button"
            disabled={disabled || picked.length === PICTURES_NEEDED}
            className="press flex min-h-24 flex-col items-center justify-center rounded-[1.75rem] bg-white text-lg font-bold shadow-[0_0_0_1px_var(--color-line),var(--shadow-kids)]"
            onClick={() => onPick([...picked, picture])}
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
