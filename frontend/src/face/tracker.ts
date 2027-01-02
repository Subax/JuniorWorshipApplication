import { FaceLandmarker } from "@mediapipe/tasks-vision";
import loader from "@mediapipe/tasks-vision/vision_wasm_internal.js?url";
import binary from "@mediapipe/tasks-vision/vision_wasm_internal.wasm?url";
import model from "./face_landmarker.task?url";

/** 지금 보이는 얼굴 하나. 자리와 크기는 화면에 보이는 가운데 정사각형에 대한 비율, 각도는 도. */
export interface Head {
  x: number;
  y: number;
  width: number;
  /** 아이의 왼쪽을 보면 커진다. */
  turn: number;
  /** 위를 보면 커진다. */
  lift: number;
  /** 어깨 쪽으로 기울인 각도. */
  tilt: number;
  /** 비슷한 크기의 다른 얼굴이 함께 보인다. */
  crowded: boolean;
}

export interface Tracker {
  look: (video: HTMLVideoElement) => Head | null;
  close: () => void;
}

const DEGREES = 180 / Math.PI;

/** 얼굴의 점 478개와 각도를 이 기기에서 계산한다. 영상은 밖으로 보내지 않고, 필요한 파일도 모두 이 서버에서 받는다. */
export async function openTracker(): Promise<Tracker> {
  const landmarker = await FaceLandmarker.createFromOptions(
    { wasmLoaderPath: loader, wasmBinaryPath: binary },
    { baseOptions: { modelAssetPath: model, delegate: "CPU" }, runningMode: "VIDEO", numFaces: 2, outputFacialTransformationMatrixes: true },
  );
  let last = 0;
  return {
    look(video) {
      last = Math.max(last + 1, performance.now());
      const found = landmarker.detectForVideo(video, last);
      const short = Math.min(video.videoWidth, video.videoHeight);
      const faces = found.faceLandmarks.map((points, at) => {
        const xs = points.map((point) => point.x * video.videoWidth);
        const ys = points.map((point) => point.y * video.videoHeight);
        const [left, right, top, bottom] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
        // 열 순서로 적은 4x4 행렬. 세 번째 열이 얼굴이 향하는 쪽이다.
        const m = found.facialTransformationMatrixes[at]!.data;
        return {
          x: ((left + right) / 2 - video.videoWidth / 2) / short + 0.5,
          y: ((top + bottom) / 2 - video.videoHeight / 2) / short + 0.5,
          width: (right - left) / short,
          turn: Math.atan2(m[8]!, m[10]!) * DEGREES,
          lift: Math.atan2(m[9]!, Math.hypot(m[8]!, m[10]!)) * DEGREES,
          tilt: Math.atan2(m[1]!, m[0]!) * DEGREES,
        };
      });
      // 동그라미 밖으로 잘려 보이지 않는 사람은 세지 않는다.
      const [near, next] = faces.filter((face) => Math.abs(face.x - 0.5) < 0.5 && Math.abs(face.y - 0.5) < 0.5).sort((a, b) => b.width - a.width);
      return near ? { ...near, crowded: next !== undefined && next.width > near.width / 2 } : null;
    },
    close: () => landmarker.close(),
  };
}
