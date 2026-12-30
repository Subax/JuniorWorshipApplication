import { Icon } from "../../icons";
import { pagesOf } from "./week";

/** 글이 다 들어가는 가장 큰 크기. 값은 그림 너비의 백분율(cqw)이고, 한글 한 글자를 정사각형으로 본다. */
function sizeOf(text: string): number {
  const lines = text.split("\n");
  for (let size = 7; size > 2; size -= 0.25) {
    const room = 78 / size;
    const rows = lines.reduce((sum, line) => sum + Math.max(1, Math.ceil(line.length / room)), 0);
    if (rows * size * 1.4 <= 47) return size;
  }
  return 2;
}

/** 자막 한 장을 16:9로 그린다. < >로 묶은 말은 빨간색이고 기호는 보이지 않는다. */
export const Picture = ({ text, video = false, font }: { text: string; video?: boolean; font: string }) => (
  <div className="@container w-full">
    <div
      data-picture
      className="grid aspect-video place-items-center overflow-hidden rounded-[2.5cqw] bg-[#0b0f0c] px-[8cqw] text-center text-white"
      style={{ fontFamily: font ? `"${font}", var(--font-sans)` : undefined }}
    >
      {video ? (
        <span className="flex flex-col items-center gap-[2cqw]" style={{ fontSize: "6cqw" }}>
          <Icon name="play" className="size-[12cqw]" />
          영상 자리
        </span>
      ) : (
        <p className="leading-[1.4] font-semibold whitespace-pre-line" style={{ fontSize: `${sizeOf(text)}cqw` }}>
          {text.split(/<([^<>]*)>/).map((piece, at) =>
            at % 2 ? (
              <span key={at} className="text-[#ff6b5e]">
                {piece}
              </span>
            ) : (
              piece
            ),
          )}
        </p>
      )}
    </div>
  </div>
);

/** 글 하나가 만드는 모든 장. 나뉘면 몇 번째 장인지 함께 적는다. */
export function Pictures({ text, video, font, lines }: { text: string; video?: boolean; font: string; lines?: number | null }) {
  const pages = video ? [""] : pagesOf(text, lines);
  if (pages.length === 0) pages.push("");
  // 낮은 화면에서도 그림 아래의 글 칸이 보이도록 너비를 화면 높이에 맞춘다.
  return (
    <div className={pages.length > 1 ? "grid grid-cols-2 gap-3" : "max-w-[60dvh]"}>
      {pages.map((page, at) => (
        <figure key={at}>
          <Picture text={page} video={video} font={font} />
          {pages.length > 1 && <figcaption className="mt-1 text-soft">{at + 1}번째 장</figcaption>}
        </figure>
      ))}
    </div>
  );
}
