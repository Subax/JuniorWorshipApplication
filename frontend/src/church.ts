import type { CSSProperties } from "react";
import { type Backdrop, type Church, type Theme, get } from "./api";

/** 교회의 색과 이름을 화면에 적용한다. */
export async function loadChurch(): Promise<Church> {
  const church = await get<Church>("/church");
  for (const [name, color] of Object.entries(church.theme)) {
    document.documentElement.style.setProperty(`--church-${name}`, color);
  }
  document.title = church.ministry;
  return church;
}

export const pictureUrl = (id: string) => `/api/church/pictures/${id}`;

/** 배경 사진 위에 바탕색을 덮는다. 농도는 글자색이 잘 보이도록 서버가 정한다. */
export const backdropStyle = ({ url, veil }: Backdrop): CSSProperties => {
  const cover = `color-mix(in srgb, var(--color-paper) ${veil * 100}%, transparent)`;
  return { background: `linear-gradient(${cover}, ${cover}), url("${url}") center / cover no-repeat` };
};

/** 아직 적용하지 않은 색을 한 부분에만 입힌다. style.css에서 만드는 색과 같은 식이다. */
export const themeStyle = ({ main, ink, button, paper }: Theme) =>
  ({
    "--color-main": main,
    "--color-ink": ink,
    "--color-button": button,
    "--color-paper": paper,
    "--color-soft": `color-mix(in srgb, ${ink} 78%, white)`,
    "--color-line": `color-mix(in srgb, ${ink} 12%, white)`,
    "--color-leaf": `color-mix(in srgb, ${main} 15%, white)`,
  }) as CSSProperties;
