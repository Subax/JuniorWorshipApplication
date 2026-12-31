import { Component, type ReactNode, Suspense, lazy } from "react";
import { Loading } from "./loading";

/** 동영상을 여는 화면에서만 받는다. */
const Screen = lazy(() => import("./playerScreen"));

interface PlayerProps {
  src: string;
  title: string;
  poster?: string;
  /** 16:9 화면의 너비. */
  width?: string;
  /** 이 브라우저가 열지 못하는 형식일 때 대신 보여 준다. */
  fallback?: ReactNode;
}

export const Player = (props: PlayerProps) => (
  <Guard fallback={props.fallback}>
    <Suspense fallback={<Loading text="동영상을 여는 중" slow />}>
      <Screen {...props} />
    </Suspense>
  </Guard>
);

/** 플레이어를 내려받지 못해도 화면 전체가 멈추지 않게 한다. */
class Guard extends Component<{ fallback?: ReactNode; children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };
  static getDerivedStateFromError = () => ({ failed: true });
  override render = () => (this.state.failed ? (this.props.fallback ?? <p role="alert">동영상을 열지 못했습니다. 화면을 새로고침해 주세요.</p>) : this.props.children);
}
