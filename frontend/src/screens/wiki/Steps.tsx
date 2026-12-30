import { Icon } from "../../icons";
import { useWidth } from "../../screen";

const NAMES = ["자료 선택", "내용 확인", "위키 저장"];

/** 행사 정리의 세 단계 중 지금 있는 곳. now가 3이면 모두 마쳤다. */
export function Steps({ now }: { now: number }) {
  const { phone } = useWidth();
  return (
    <ol aria-label="진행 단계" className="mb-6 grid grid-cols-3 gap-1.5">
      {NAMES.map((name, at) => (
        <li key={name} aria-current={at === now ? "step" : undefined}>
          <span className={`block h-1.5 rounded-full ${at === now ? "bg-button" : at < now ? "bg-main" : "bg-leaf"}`} />
          <span className={`mt-2 flex items-center gap-1.5 leading-snug ${at === now ? "font-bold" : "text-soft"}`}>
            {!phone && (at < now ? <Icon name="check" className="size-4.5" /> : <span className="tabular-nums">{at + 1}</span>)}
            {name}
          </span>
        </li>
      ))}
    </ol>
  );
}
