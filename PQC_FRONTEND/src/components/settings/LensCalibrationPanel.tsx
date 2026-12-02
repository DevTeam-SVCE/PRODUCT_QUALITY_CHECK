import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Camera, RefreshCw, Trash2 } from 'lucide-react';
import {
  createLensCalibration,
  describeApiError,
  getLensCalibration,
  resetLensCalibration,
  type LensCalibrationResult,
  type LensCalibrationStatus,
} from '../../api/pqcApi';

const MIN_PHOTOS = 8;
const MAX_PHOTOS = 40;

/**
 * Lens calibration for the capture camera (GET/POST /api/v1/capture/lens-calibration).
 * Photos are taken from the same browser camera stream (1920x1080) that the reference-frame capture uses,
 * so the calibration matches the frames the backend measures.
 */
export const LensCalibrationPanel: React.FC = () => {
  const [status, setStatus] = useState<LensCalibrationStatus | null>(null);
  const [result, setResult] = useState<LensCalibrationResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [board, setBoard] = useState('9x6');
  const [squareMm, setSquareMm] = useState('25');
  const [photos, setPhotos] = useState<Array<{ blob: Blob; url: string }>>([]);
  const [cameraOn, setCameraOn] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);

  const refresh = useCallback(async () => {
    try {
      setStatus(await getLensCalibration());
    } catch (err) {
      setError(describeApiError(err));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const stopCamera = useCallback(() => {
    streamRef.current?.getTracks().forEach((tr) => tr.stop());
    streamRef.current = null;
    setCameraOn(false);
  }, []);

  useEffect(() => stopCamera, [stopCamera]);

  useEffect(() => {
    if (cameraOn && videoRef.current && streamRef.current) {
      videoRef.current.srcObject = streamRef.current;
      videoRef.current.play().catch(() => undefined);
    }
  }, [cameraOn]);

  const startCamera = async () => {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setError('Camera is not available in this browser (needs https or localhost).');
      return;
    }
    try {
      // Same request as the capture panel: the calibration must match the capture stream's resolution.
      streamRef.current = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } },
        audio: false,
      });
      setCameraOn(true);
    } catch (err) {
      setError(`Camera could not start: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const takePhoto = () => {
    const video = videoRef.current;
    if (!video || video.videoWidth === 0) return;
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d')?.drawImage(video, 0, 0);
    canvas.toBlob(
      (blob) => {
        if (blob) setPhotos((prev) => [...prev, { blob, url: URL.createObjectURL(blob) }].slice(0, MAX_PHOTOS));
      },
      'image/jpeg',
      0.95,
    );
  };

  const clearPhotos = () => {
    photos.forEach((p) => URL.revokeObjectURL(p.url));
    setPhotos([]);
    setResult(null);
  };

  const compute = async () => {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const res = await createLensCalibration({
        photos: photos.map((p) => p.blob),
        board: board.trim(),
        squareMm: Number(squareMm),
      });
      setResult(res);
      setStatus(res);
      stopCamera();
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const reset = async () => {
    setBusy(true);
    setError(null);
    try {
      setStatus(await resetLensCalibration());
      setResult(null);
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6">
      <h2 className="font-display text-base font-semibold text-[#17232D]">Lens calibration (capture camera)</h2>
      <p className="mt-1 text-xs text-[#647586]">
        Corrects the tablet lens distortion and gives the backend the real field of view, so reference-frame captures
        measure true mm. Print a chessboard, tape it flat, and take 15–25 photos with this device at different
        positions and tilts, covering the whole view. Redo it if you change device, zoom or orientation.
      </p>

      <div className="mt-3 text-xs text-[#455563]">
        {status === null ? (
          'Checking…'
        ) : status.calibrated ? (
          <span>
            <span className="font-semibold text-[#16A36A]">Calibrated</span> ({status.source}) ·{' '}
            {status.image_size?.join('×')} · RMS {status.rms_px?.toFixed(3)} px
            {status.photos ? ` · ${status.photos} photos` : ''}
            {status.board ? ` · board ${status.board}` : ''}
            {status.created_at ? ` · ${new Date(status.created_at).toLocaleString()}` : ''}
          </span>
        ) : (
          <span>
            <span className="font-semibold text-[#C77A12]">Not calibrated</span>: no lens correction, assumed field of
            view (mm values are approximate).
          </span>
        )}
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="text-xs font-medium text-[#455563]">
          board inner corners (COLSxROWS)
          <input
            value={board}
            onChange={(e) => setBoard(e.target.value)}
            placeholder="9x6 for a 10x7-square board"
            className="mt-1 w-full rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2 text-sm text-[#17232D]"
          />
        </label>
        <label className="text-xs font-medium text-[#455563]">
          square size (mm)
          <input
            type="number"
            min="0"
            step="any"
            value={squareMm}
            onChange={(e) => setSquareMm(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2 text-sm text-[#17232D]"
          />
        </label>
      </div>

      {cameraOn && (
        <video
          ref={videoRef}
          autoPlay
          playsInline
          muted
          className="mt-4 h-[280px] w-full rounded-lg bg-[#17232D] object-contain"
        />
      )}

      {photos.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {photos.map((p, i) => (
            <img key={p.url} src={p.url} alt={`chessboard photo ${i + 1}`} className="h-12 rounded border" />
          ))}
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-2">
        {cameraOn ? (
          <button
            type="button"
            onClick={takePhoto}
            disabled={photos.length >= MAX_PHOTOS}
            className="inline-flex items-center gap-1.5 rounded-md bg-[#087E8B] px-3.5 py-2 text-xs font-semibold text-white disabled:opacity-60"
          >
            <Camera className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Take photo ({photos.length})</span>
          </button>
        ) : (
          <button
            type="button"
            onClick={startCamera}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#087E8B] px-3.5 py-2 text-xs font-semibold text-[#087E8B]"
          >
            <Camera className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Start camera</span>
          </button>
        )}
        <button
          type="button"
          onClick={compute}
          disabled={busy || photos.length < MIN_PHOTOS}
          className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3.5 py-2 text-xs font-medium text-[#17232D] disabled:opacity-60"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${busy ? 'animate-spin' : ''}`} aria-hidden="true" />
          <span>
            Compute calibration{photos.length < MIN_PHOTOS ? ` (need ${MIN_PHOTOS - photos.length} more)` : ''}
          </span>
        </button>
        {photos.length > 0 && (
          <button
            type="button"
            onClick={clearPhotos}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] px-3.5 py-2 text-xs text-[#455563]"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Clear photos</span>
          </button>
        )}
        {status?.calibrated && status.source === 'api' && (
          <button
            type="button"
            onClick={reset}
            disabled={busy}
            className="rounded-md border border-[#DCE3E8] px-3.5 py-2 text-xs text-[#DC5454] disabled:opacity-60"
          >
            Remove calibration
          </button>
        )}
      </div>

      {result && (
        <p className="mt-3 text-xs text-[#455563]">
          Chessboard found in {result.per_photo.filter((p) => p.ok).length} of {result.per_photo.length} photos ·
          RMS {result.rms_px?.toFixed(3)} px.
          {result.warning && <span className="text-[#C77A12]"> {result.warning}.</span>} New captures use it.
        </p>
      )}
      {error && (
        <p role="alert" className="mt-3 text-xs text-[#DC5454]">
          {error}
        </p>
      )}
    </section>
  );
};
