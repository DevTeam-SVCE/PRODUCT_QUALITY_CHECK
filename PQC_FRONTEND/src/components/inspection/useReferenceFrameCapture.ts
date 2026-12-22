import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ApiError,
  closeCaptureSession,
  describeApiError,
  openCaptureSession,
  postCaptureFrame,
  requestManualCapture,
  type CaptureFrameResponse,
  type CaptureResult,
} from '../../api/pqcApi';

export interface ReferenceFrameCaptureOptions {
  /** Run the loop (camera live, stream ready, no image chosen yet). */
  enabled: boolean;
  videoRef: React.RefObject<HTMLVideoElement | null>;
  partHeightMm: number;
  /** Use a capture as soon as the backend makes one (otherwise only after captureNow). */
  autoCapture: boolean;
  /** Called with the backend's capture (rectified image + mm/px); the loop stops after it. */
  onCapture: (cap: CaptureResult, signal?: AbortSignal) => Promise<void>;
  onError: (message: string) => void;
}

/**
 * Live reference-frame capture: camera frames are posted one after another to a backend capture session
 * (POST /api/v1/capture/sessions/{id}/frames). The backend checks every frame (A4 frame visible, aligned, close
 * enough, lit, steady, sharp) and captures only when all checks pass, exactly like the standalone camera app. An
 * expired session is reopened; the session is closed when the loop stops.
 */
export function useReferenceFrameCapture({
  enabled,
  videoRef,
  partHeightMm,
  autoCapture,
  onCapture,
  onError,
}: ReferenceFrameCaptureOptions) {
  const [frameStatus, setFrameStatus] = useState<CaptureFrameResponse | null>(null);
  const [linkError, setLinkError] = useState<string | null>(null);
  const [manualPending, setManualPending] = useState(false);
  const [lensCalibrated, setLensCalibrated] = useState<boolean | null>(null);
  const sessionRef = useRef<string | null>(null);
  const autoRef = useRef(autoCapture);
  autoRef.current = autoCapture;
  const manualPendingRef = useRef(false);
  // callbacks through refs: a parent re-render must not restart a live session
  const onCaptureRef = useRef(onCapture);
  onCaptureRef.current = onCapture;
  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    let sessionId: string | null = null;
    const controller = new AbortController();
    const grab = document.createElement('canvas');
    const sleep = (ms: number) => new Promise((r) => window.setTimeout(r, ms));

    const run = async () => {
      while (!cancelled) {
        try {
          if (!sessionId) {
            const opened = await openCaptureSession({ part_height_mm: partHeightMm }, controller.signal);
            sessionId = opened.session_id;
            sessionRef.current = sessionId;
            setLensCalibrated(opened.lens_calibrated);
          }
          const video = videoRef.current;
          if (!video || video.videoWidth === 0 || video.videoHeight === 0) {
            await sleep(100);
            continue;
          }
          grab.width = video.videoWidth;
          grab.height = video.videoHeight;
          const ctx = grab.getContext('2d');
          if (!ctx) throw new Error('Canvas is not available in this browser.');
          ctx.drawImage(video, 0, 0, grab.width, grab.height);
          const blob = await new Promise<Blob | null>((r) => grab.toBlob(r, 'image/jpeg', 0.9));
          if (cancelled) break;
          if (!blob) continue;
          const st = await postCaptureFrame(sessionId, blob, controller.signal);
          if (cancelled) break;
          setFrameStatus(st);
          setLinkError(null);
          if (st.captured && (autoRef.current || manualPendingRef.current)) {
            manualPendingRef.current = false;
            setManualPending(false);
            await onCaptureRef.current(st.captured, controller.signal);
            break;
          }
        } catch (err) {
          if (cancelled || (err instanceof DOMException && err.name === 'AbortError')) break;
          if (err instanceof ApiError && err.errorCode === 'CAPTURE_SESSION_NOT_FOUND') {
            sessionId = null; // expired: open a new one
            continue;
          }
          setLinkError(describeApiError(err));
          await sleep(800);
        }
      }
    };
    void run();

    return () => {
      cancelled = true;
      controller.abort();
      if (sessionId) closeCaptureSession(sessionId).catch(() => undefined);
      sessionRef.current = null;
      manualPendingRef.current = false;
      setManualPending(false);
      setFrameStatus(null);
      setLinkError(null);
    };
  }, [enabled, partHeightMm, videoRef]);

  /** Capture button: use the verified capture, or ask the backend for a manual capture (needs the 4 corners). */
  const captureNow = useCallback(async () => {
    const st = frameStatus;
    if (st?.state === 'captured' && st.last_capture) {
      try {
        await onCaptureRef.current(st.last_capture);
      } catch (err) {
        onErrorRef.current(describeApiError(err));
      }
      return;
    }
    const sid = sessionRef.current;
    if (!sid) return;
    try {
      manualPendingRef.current = true;
      setManualPending(true);
      await requestManualCapture(sid);
    } catch (err) {
      manualPendingRef.current = false;
      setManualPending(false);
      onErrorRef.current(describeApiError(err));
    }
  }, [frameStatus]);

  return { frameStatus, linkError, manualPending, lensCalibrated, captureNow };
}
