/** user는 화면 쪽, environment는 기기 뒤쪽의 카메라. */
export type Facing = "user" | "environment";

export const openCamera = (facing: Facing) => {
  // http 주소에서는 브라우저가 카메라 기능을 아예 주지 않는다.
  if (!navigator.mediaDevices) throw new DOMException("", "SecurityError");
  return navigator.mediaDevices.getUserMedia({ video: { facingMode: facing, width: { ideal: 1280 }, height: { ideal: 720 } } });
};

export const closeCamera = (stream: MediaStream | null) => stream?.getTracks().forEach((track) => track.stop());

/** 지금 보이는 장면을 줄여서 꺼낸다. square면 화면에 보이는 가운데 정사각형만 담는다. */
export function grab(video: HTMLVideoElement, px: number, square = false): Promise<Blob> {
  const short = Math.min(video.videoWidth, video.videoHeight);
  const [width, height] = square ? [short, short] : [video.videoWidth, video.videoHeight];
  const shrink = Math.min(1, px / Math.max(width, height));
  const frame = new OffscreenCanvas(Math.round(width * shrink), Math.round(height * shrink));
  frame
    .getContext("2d")!
    .drawImage(video, (video.videoWidth - width) / 2, (video.videoHeight - height) / 2, width, height, 0, 0, frame.width, frame.height);
  return frame.convertToBlob({ type: "image/jpeg", quality: 0.85 });
}

export const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));
