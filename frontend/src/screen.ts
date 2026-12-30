import { useEffect, useState } from "react";
import { type MyScreen, type TextSize, call } from "./api";

const SAVED_SIZE = "text-size";
export const TEXT_SIZES: { size: TextSize; px: number; label: string }[] = [
  { size: "normal", px: 16, label: "보통" },
  { size: "large", px: 18, label: "큼" },
  { size: "larger", px: 20, label: "아주 큼" },
];

export const textSize = () => Number(localStorage.getItem(SAVED_SIZE)) || TEXT_SIZES[0]!.px;
export const pxOf = (size: TextSize) => TEXT_SIZES.find((each) => each.size === size)!.px;

/** 계정에 저장해서 다른 기기에서도 같은 크기로 보인다. */
export async function saveTextSize(size: TextSize): Promise<MyScreen> {
  applyTextSize(pxOf(size));
  return call<MyScreen>("PUT", "/me/screen", { text_size: size, step: "text_size" });
}

/** 모든 크기가 rem이어서 바탕 글자 크기만 바꾼다. 로그인하기 전에도 쓰도록 기기에 남겨 둔다. */
export function applyTextSize(px = textSize()) {
  localStorage.setItem(SAVED_SIZE, `${px}`);
  document.documentElement.style.fontSize = `${px}px`;
  dispatchEvent(new Event("resize"));
}

/** 글자를 키우면 칸을 줄이도록, 화면 너비를 글자 배율로 나눈다. */
const measure = () => (innerWidth * 16) / textSize();

export function useWidth() {
  const [width, setWidth] = useState(measure);
  useEffect(() => {
    const update = () => setWidth(measure());
    addEventListener("resize", update);
    return () => removeEventListener("resize", update);
  }, []);
  return { rail: width <= 1240, tight: width <= 1080, phone: width <= 760 };
}
