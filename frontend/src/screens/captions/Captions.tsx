import type { ReactNode } from "react";
import type { Me } from "../../api";
import { Stage } from "../../Stage";
import { AddScreen } from "./Add";
import { Board } from "./Board";
import { Editor } from "./Editor";
import { LinksScreen } from "./Links";

const isSunday = (day: string) => /^\d{4}-\d\d-\d\d$/.test(day) && new Date(day).getUTCDay() === 0;

/** 주일 준비판, 원고 등록, 한 주의 자막, 원고 링크. */
export function CaptionsScreen({ me, rest: [day, spot], tabs }: { me: Me; rest: string[]; tabs: ReactNode }) {
  const edits = me.role === "admin" || me.roles.includes("pastor") || me.roles.includes("broadcast");
  if (day === undefined || !(isSunday(day) || (edits && (day === "links" || day === "add"))))
    return (
      <Stage title="예배" tabs={tabs} scrollKey="board">
        <Board me={me} />
      </Stage>
    );
  if (day === "links") return <LinksScreen />;
  if (day === "add") return <AddScreen />;
  if (spot === "add" && edits) return <AddScreen key={day} day={day} />;
  return <Editor key={day} day={day} spot={spot} edits={edits} />;
}
