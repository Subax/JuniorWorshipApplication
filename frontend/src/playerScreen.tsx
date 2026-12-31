import "@videojs/react/video/skin.css";
import "./player.css";
import { I18nProvider } from "@videojs/react/i18n";
import korean from "@videojs/react/i18n/locales/ko";
import { Video, VideoPlayer, VideoSkin } from "@videojs/react/video";
import { type CSSProperties, type ReactNode, useState } from "react";

const LOOK = {
  "--media-accent-color": "var(--color-main)",
  "--media-accent-text-color": "var(--color-ink)",
  "--media-font-family": "inherit",
  "--media-scale-unit": "1.125rem",
} as CSSProperties;

export default function PlayerScreen({ src, title, poster, width = "100%", fallback }: { src: string; title: string; poster?: string; width?: string; fallback?: ReactNode }) {
  const [failed, setFailed] = useState(false);
  if (failed && fallback) return fallback;
  return (
    <I18nProvider locale="ko" translations={korean}>
      <VideoPlayer poster={poster}>
        <VideoSkin style={{ ...LOOK, width, height: "auto", aspectRatio: "16 / 9", marginInline: "auto" }}>
          <Video src={src} aria-label={title} playsInline preload="metadata" onError={() => setFailed(true)} />
        </VideoSkin>
      </VideoPlayer>
    </I18nProvider>
  );
}
