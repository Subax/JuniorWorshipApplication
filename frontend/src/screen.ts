import { useEffect, useState } from "react";

const SAVED_SIZE = "text-size";
export const TEXT_SIZES = [
  { px: 16, label: "보통" },
  { px: 18, label: "큼" },
  { px: 20, label: "아주 큼" },
];

export const textSize = () => Number(localStorage.getItem(SAVED_SIZE)) || TEXT_SIZES[0]!.px;

/** 모든 크기가 rem이어서 바탕 글자 크기만 바꾼다. 기기마다 저장한다. */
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
