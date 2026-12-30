import { Icon } from "../icons";

export const MAX_QUANTITY = 20;

/** 한 권씩 늘리고 줄인다. */
export function Quantity({ value, onChange }: { value: number; onChange: (value: number) => void }) {
  const look = "press grid size-15 shrink-0 place-items-center rounded-2xl bg-white text-button inset-ring inset-ring-rim";
  return (
    <div className="flex items-center justify-between gap-3 rounded-3xl bg-white p-3 shadow-[0_0_0_1px_var(--color-line),var(--shadow-lift)]">
      <button type="button" aria-label="한 권 빼기" className={look} disabled={value <= 1} onClick={() => onChange(value - 1)}>
        <Icon name="minus" className="size-7" />
      </button>
      <output className="text-3xl font-bold tabular-nums">{value}권</output>
      <button type="button" aria-label="한 권 더하기" className={look} disabled={value >= MAX_QUANTITY} onClick={() => onChange(value + 1)}>
        <Icon name="plus" className="size-7" />
      </button>
    </div>
  );
}
