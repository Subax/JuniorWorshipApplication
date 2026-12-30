import { type Church, get } from "./api";

/** 교회의 색과 이름을 화면에 적용한다. */
export async function loadChurch(): Promise<Church> {
  const church = await get<Church>("/church");
  for (const [name, color] of Object.entries(church.theme)) {
    document.documentElement.style.setProperty(`--church-${name}`, color);
  }
  document.title = church.ministry;
  return church;
}
