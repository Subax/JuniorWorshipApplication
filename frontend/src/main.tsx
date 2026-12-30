import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { isOutside } from "./route";
import { applyTextSize } from "./screen";
import "./style.css";

/** 교회 밖에서 여는 화면에서는 선생님 화면의 코드를 내려받지 않는다. */
const outside = isOutside();
addEventListener("hashchange", () => isOutside() !== outside && location.reload());

applyTextSize();
const root = document.getElementById("root")!;
(outside ? import("./outside/Outside").then((module) => module.Outside) : import("./App").then((module) => module.App)).then(
  (Screen) =>
    createRoot(root).render(
      <StrictMode>
        <Screen />
      </StrictMode>,
    ),
  () => {
    root.textContent = "화면을 불러오지 못했습니다. 인터넷 연결을 확인하고 다시 열어 주세요.";
  },
);
