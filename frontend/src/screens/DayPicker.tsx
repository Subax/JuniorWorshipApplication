import { useState } from "react";
import { IconButton } from "../Stage";
import { Actions, Button, Dialog, koreanDate } from "../ui";

const DAY_MS = 86_400_000;
const WEEKDAYS = [..."일월화수목금토"];

/** 날짜 글자만 다루므로 시간대에 따라 하루가 밀리지 않도록 UTC로 계산한다. */
export const shiftDay = (day: string, days: number) => new Date(Date.parse(day) + days * DAY_MS).toISOString().slice(0, 10);
const weekdayOf = (day: string) => new Date(day).getUTCDay();
/** 그날이 주일이면 그날, 아니면 바로 앞의 주일. */
export const sundayBefore = (day: string) => shiftDay(day, -weekdayOf(day));

/** "2027-08"에서 몇 달 앞이나 뒤의 달. */
export const shiftMonth = (month: string, by: number) => {
  const [year, number] = month.split("-").map(Number) as [number, number];
  return new Date(Date.UTC(year, number - 1 + by, 1)).toISOString().slice(0, 7);
};

/** 한 달을 펼쳐 놓고 하루를 누르는 달력. 글자로 날짜를 적는 일이 없다. */
export function DayPicker({ day, last, onPick, onClose }: { day: string; last: string; onPick: (day: string) => void; onClose: () => void }) {
  const [month, setMonth] = useState(day.slice(0, 7));
  const first = `${month}-01`;
  const days = Array.from({ length: 31 }, (_, n) => shiftDay(first, n)).filter((each) => each.startsWith(month));
  const [year, number] = month.split("-").map(Number);
  return (
    <Dialog title="날짜 선택" onClose={onClose}>
      <div className="flex items-center justify-between">
        <IconButton icon="chevron-left" label="이전 달" onClick={() => setMonth(shiftMonth(month, -1))} />
        <p aria-live="polite" className="text-lg font-bold">
          {year}년 {number}월
        </p>
        <IconButton icon="chevron-right" label="다음 달" disabled={month >= last.slice(0, 7)} onClick={() => setMonth(shiftMonth(month, 1))} />
      </div>
      <div className="mt-2 grid grid-cols-7 gap-0.5 text-center">
        {WEEKDAYS.map((name) => (
          <span key={name} aria-hidden className={`py-1 ${name === "일" ? "font-semibold text-button" : "text-soft"}`}>
            {name}
          </span>
        ))}
        {days.map((each, index) => (
          <button
            key={each}
            type="button"
            disabled={each > last}
            aria-label={koreanDate(each)}
            aria-pressed={each === day}
            style={index === 0 ? { gridColumnStart: weekdayOf(each) + 1 } : undefined}
            className={`press min-h-12 rounded-xl tabular-nums hover:bg-leaf aria-pressed:bg-main aria-pressed:font-bold ${weekdayOf(each) === 0 ? "bg-leaf font-semibold" : ""}`}
            onClick={() => onPick(each)}
          >
            {index + 1}
          </button>
        ))}
      </div>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
      </Actions>
    </Dialog>
  );
}
