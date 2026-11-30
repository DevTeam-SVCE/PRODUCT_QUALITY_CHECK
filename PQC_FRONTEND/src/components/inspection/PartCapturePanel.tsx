import React, { useCallback, useEffect, useRef, useState } from 'react';
import { motion } from 'motion/react';
import {
  AlertCircle,
  ArrowRight,
  Camera,
  CheckCircle2,
  ImagePlus,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Trash2,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { useAppTranslation } from '../../i18n/LanguageContext';
import type {
  CameraPermissionState,
  PartImageFile,
  StepReferenceFile,
} from '../../types/inspection';
import { formatBytes, validatePartImageFile } from '../../utils/inspectionValidation';
import { FLANGE_GEOMETRY_SPEC, holePolarToXY } from '../3d/flangeGeometrySpec';

interface PartCapturePanelProps {
  variant: 'quick' | 'stage2';
  stepReference: StepReferenceFile | null;
  partImage: PartImageFile | null;
  onPartImageChange: (image: PartImageFile | null) => void;
  onRequestScrollToStep?: () => void;
  onBackToStep?: () => void;
  onContinueToInspection: () => void;
  headingId?: string;
}

export const PartCapturePanel: React.FC<PartCapturePanelProps> = ({
  variant,
  stepReference,
  partImage,
  onPartImageChange,
  onRequestScrollToStep,
  onBackToStep,
  onContinueToInspection,
  headingId = 'capture-panel-heading',
}) => {
  const { t, effectiveReducedMotion } = useAppTranslation();

  const [captureMethod, setCaptureMethod] = useState<'camera' | 'upload'>('camera');
  const [autoCaptureEnabled, setAutoCaptureEnabled] = useState(true);
  const [autoCountdown, setAutoCountdown] = useState<number | null>(null);
  const [cameraState, setCameraState] = useState<CameraPermissionState>('idle');
  const [cameraStreamReady, setCameraStreamReady] = useState(false);
  const [isDraggingImage, setIsDraggingImage] = useState(false);
  const [imageError, setImageError] = useState<string | null>(null);
  const [imageZoom, setImageZoom] = useState(1);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const imageInputRef = useRef<HTMLInputElement | null>(null);

  const stopCameraStream = useCallback(() => {
    setCameraStreamReady(false);
    setAutoCountdown(null);
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((tr) => tr.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
  }, []);

  useEffect(() => {
    return () => {
      stopCameraStream();
    };
  }, [stopCameraStream]);

  // Attach active MediaStream whenever <video> mounts
  useEffect(() => {
    if (
      captureMethod === 'camera' &&
      cameraState === 'active' &&
      streamRef.current &&
      videoRef.current
    ) {
      const video = videoRef.current;
      if (video.srcObject !== streamRef.current) {
        video.srcObject = streamRef.current;
      }
      if (video.readyState >= 2 && video.videoWidth > 0) {
        setCameraStreamReady(true);
      }
      video.play().catch(() => {
        // Autoplay muted preview fallback
      });
    }
  }, [captureMethod, cameraState]);

  const captureFromCamera = useCallback(() => {
    const video = videoRef.current;
    if (!video || video.videoWidth === 0 || video.videoHeight === 0) {
      setImageError(t.inspection.cameraWarmingBtn);
      return;
    }
    setImageError(null);
    setAutoCountdown(null);
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

    canvas.toBlob(
      (blob) => {
        if (!blob) return;
        const previewUrl = URL.createObjectURL(blob);
        onPartImageChange({
          id: `img-${Date.now()}`,
          fileName: `captured_part_${Date.now()}.jpg`,
          fileSizeBytes: blob.size,
          mimeType: 'image/jpeg',
          source: 'camera',
          previewUrl,
          capturedAt: new Date().toISOString(),
          width: canvas.width,
          height: canvas.height,
          rawFile: new File([blob], 'captured_part.jpg', { type: 'image/jpeg' }),
        });
        setImageZoom(1);
        stopCameraStream();
        setCameraState('idle');
      },
      'image/jpeg',
      0.92,
    );
  }, [onPartImageChange, stopCameraStream, t.inspection.cameraWarmingBtn]);

  // Direct Auto-Capture timer once camera video frame is ready
  useEffect(() => {
    if (
      captureMethod !== 'camera' ||
      cameraState !== 'active' ||
      !cameraStreamReady ||
      !autoCaptureEnabled ||
      partImage
    ) {
      setAutoCountdown(null);
      return;
    }

    setAutoCountdown(2);
    const tickTimer = window.setTimeout(() => {
      setAutoCountdown(1);
    }, 750);
    const snapTimer = window.setTimeout(() => {
      captureFromCamera();
    }, 1500);

    return () => {
      window.clearTimeout(tickTimer);
      window.clearTimeout(snapTimer);
    };
  }, [
    captureMethod,
    cameraState,
    cameraStreamReady,
    autoCaptureEnabled,
    partImage,
    captureFromCamera,
  ]);

  const startCamera = async () => {
    setImageError(null);
    setCaptureMethod('camera');
    setCameraStreamReady(false);
    setAutoCountdown(null);
    if (typeof window !== 'undefined' && !window.isSecureContext) {
      setCameraState('insecure_context');
      return;
    }
    if (
      typeof navigator === 'undefined' ||
      !navigator.mediaDevices ||
      !navigator.mediaDevices.getUserMedia
    ) {
      setCameraState('unavailable');
      return;
    }

    stopCameraStream();
    setCameraState('requesting');

    const attachStream = (stream: MediaStream) => {
      streamRef.current = stream;
      setCameraState('active');
      window.requestAnimationFrame(() => {
        const video = videoRef.current;
        if (video) {
          video.srcObject = stream;
          if (video.readyState >= 2 && video.videoWidth > 0) {
            setCameraStreamReady(true);
          }
          video.play().catch(() => {
            // Autoplay muted preview fallback
          });
        }
      });
    };

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: 'environment' },
          width: { ideal: 1280 },
          height: { ideal: 720 },
        },
        audio: false,
      });
      attachStream(stream);
    } catch (err: unknown) {
      const errName = err instanceof DOMException ? err.name : '';
      // Fallback for desktop webcams / constrained drivers that reject ideal constraints
      if (
        errName === 'OverconstrainedError' ||
        errName === 'ConstraintNotSatisfiedError' ||
        errName === 'TypeError'
      ) {
        try {
          const fallbackStream = await navigator.mediaDevices.getUserMedia({
            video: true,
            audio: false,
          });
          attachStream(fallbackStream);
          return;
        } catch (fallbackErr: unknown) {
          err = fallbackErr;
        }
      }

      stopCameraStream();
      const finalName = err instanceof DOMException ? err.name : '';
      if (
        finalName === 'NotAllowedError' ||
        finalName === 'PermissionDeniedError'
      ) {
        setCameraState('denied');
      } else if (finalName === 'SecurityError') {
        setCameraState('insecure_context');
      } else if (
        finalName === 'NotReadableError' ||
        finalName === 'TrackStartError'
      ) {
        setCameraState('busy');
      } else if (
        finalName === 'NotFoundError' ||
        finalName === 'DevicesNotFoundError' ||
        finalName === 'OverconstrainedError'
      ) {
        setCameraState('unavailable');
      } else {
        setCameraState('error');
      }
    }
  };

  const handleCaptureSamplePhoto = () => {
    setImageError(null);
    stopCameraStream();
    setCameraState('idle');

    const size = 900;
    const canvas = document.createElement('canvas');
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.fillStyle = '#1C2833';
    ctx.fillRect(0, 0, size, size);

    const cx = size / 2;
    const cy = size / 2;
    const scale = 175;
    const {
      outerRadius,
      rimInnerRadius,
      channelInnerRadius,
      centralBoreRadius,
      notchStartDeg,
      notchEndDeg,
      peripheralHoles,
      internalPocketHoles,
    } = FLANGE_GEOMETRY_SPEC;

    const grad = ctx.createRadialGradient(
      cx - 40,
      cy - 40,
      40,
      cx,
      cy,
      outerRadius * scale,
    );
    grad.addColorStop(0, '#D4DCE3');
    grad.addColorStop(0.55, '#B4BFC9');
    grad.addColorStop(1, '#8D9BA8');
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(cx, cy, outerRadius * scale, 0, Math.PI * 2);
    ctx.fill();

    ctx.save();
    ctx.fillStyle = '#1C2833';
    ctx.beginPath();
    const startRad = ((notchStartDeg - 90) * Math.PI) / 180;
    const endRad = ((notchEndDeg - 90) * Math.PI) / 180;
    ctx.arc(cx, cy, outerRadius * scale + 3, startRad, endRad, false);
    ctx.arc(cx, cy, rimInnerRadius * scale, endRad, startRad, true);
    ctx.closePath();
    ctx.fill();
    ctx.restore();

    ctx.fillStyle = '#738290';
    ctx.beginPath();
    ctx.arc(cx, cy, rimInnerRadius * scale, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = '#C8D2DC';
    ctx.beginPath();
    ctx.arc(cx, cy, channelInnerRadius * scale, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = '#1C2833';
    ctx.beginPath();
    ctx.arc(cx, cy, centralBoreRadius * scale, 0, Math.PI * 2);
    ctx.fill();

    for (const h of [...peripheralHoles, ...internalPocketHoles]) {
      const pt = holePolarToXY(h.angleDeg, outerRadius * h.radiusRatio);
      ctx.fillStyle = '#1C2833';
      ctx.beginPath();
      ctx.arc(
        cx + pt.x * scale,
        cy - pt.y * scale,
        h.holeRadius * scale,
        0,
        Math.PI * 2,
      );
      ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,0.28)';
      ctx.lineWidth = 2;
      ctx.stroke();
    }

    canvas.toBlob(
      (blob) => {
        if (!blob) return;
        const previewUrl = URL.createObjectURL(blob);
        onPartImageChange({
          id: `img-${Date.now()}`,
          fileName: 'sample_flange_capture.jpg',
          fileSizeBytes: blob.size,
          mimeType: 'image/jpeg',
          source: 'camera',
          previewUrl,
          capturedAt: new Date().toISOString(),
          width: size,
          height: size,
          rawFile: new File([blob], 'sample_flange_capture.jpg', { type: 'image/jpeg' }),
        });
        setImageZoom(1);
      },
      'image/jpeg',
      0.92,
    );
  };

  const handleImageFileSelected = (file: File | undefined) => {
    if (!file) return;
    setImageError(null);
    const check = validatePartImageFile(file);
    if (!check.valid) {
      setImageError(t.inspection.imageErrorFormat);
      return;
    }
    stopCameraStream();
    setCameraState('idle');

    const previewUrl = URL.createObjectURL(file);
    const mimeType =
      file.type === 'image/png' || file.name.toLowerCase().endsWith('.png')
        ? 'image/png'
        : 'image/jpeg';

    onPartImageChange({
      id: `img-${Date.now()}`,
      fileName: file.name,
      fileSizeBytes: file.size,
      mimeType,
      source: 'upload',
      previewUrl,
      capturedAt: new Date().toISOString(),
      rawFile: file,
    });
    setImageZoom(1);
  };

  const handleRemoveImage = () => {
    if (partImage?.previewUrl.startsWith('blob:')) {
      URL.revokeObjectURL(partImage.previewUrl);
    }
    onPartImageChange(null);
    setImageError(null);
    setImageZoom(1);
    if (imageInputRef.current) {
      imageInputRef.current.value = '';
    }
  };

  const isQuick = variant === 'quick';
  const headingText = isQuick
    ? t.inspection.quickCaptureHeading
    : t.inspection.stage2Heading;
  const supportText = isQuick
    ? t.inspection.quickCaptureSupport
    : t.inspection.stage2Support;

  return (
    <section
      aria-labelledby={headingId}
      className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6 sm:p-8 space-y-5"
    >
      {/* Panel Header + Active STEP Reference Status */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#DCE3E8] pb-4">
        <div>
          <h2
            id={headingId}
            className="font-display text-xl font-bold text-[#17232D]"
          >
            {headingText}
          </h2>
          <p className="mt-1 text-sm text-[#455563]">{supportText}</p>
        </div>

        {stepReference ? (
          <div className="flex items-center gap-3 rounded-lg border border-[#16A36A]/30 bg-[#16A36A]/8 px-3 py-2 text-xs">
            <CheckCircle2
              className="h-4 w-4 shrink-0 text-[#16A36A]"
              aria-hidden="true"
            />
            <div>
              <span className="font-semibold text-[#16A36A]">
                {t.inspection.stepReadyBadge}:
              </span>{' '}
              <span className="font-mono text-[#17232D]">
                {stepReference.fileName}
              </span>
            </div>
            {(onBackToStep || onRequestScrollToStep) && (
              <button
                type="button"
                onClick={() => {
                  if (onRequestScrollToStep) {
                    onRequestScrollToStep();
                  } else if (onBackToStep) {
                    stopCameraStream();
                    onBackToStep();
                  }
                }}
                className="ml-2 text-xs font-medium text-[#087E8B] hover:underline whitespace-nowrap"
              >
                {t.inspection.backToStepBtn}
              </button>
            )}
          </div>
        ) : (
          <div className="flex items-center gap-2 rounded-lg border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2 text-xs">
            <span className="text-[#647586]">{t.inspection.stepMissingBadge}</span>
          </div>
        )}
      </div>

      {/* Mode Switcher + Direct Auto-Capture Toggle */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <div
            role="tablist"
            aria-label="Part image input method"
            className="inline-flex rounded-lg bg-[#E9EFF2] p-1"
          >
            <button
              type="button"
              role="tab"
              aria-selected={captureMethod === 'camera'}
              onClick={() => {
                setCaptureMethod('camera');
                setImageError(null);
              }}
              className={`relative inline-flex items-center gap-2 rounded-md px-4 py-2 text-xs sm:text-sm font-medium transition-colors whitespace-nowrap ${
                captureMethod === 'camera'
                  ? 'text-[#17232D]'
                  : 'text-[#455563] hover:text-[#17232D]'
              }`}
            >
              {captureMethod === 'camera' && (
                <motion.span
                  layoutId={
                    effectiveReducedMotion
                      ? undefined
                      : `capture-method-pill-${variant}`
                  }
                  transition={{ type: 'spring', stiffness: 450, damping: 35 }}
                  className="absolute inset-0 rounded-md bg-[#FFFFFF] shadow-sm"
                />
              )}
              <Camera className="relative z-10 h-4 w-4" aria-hidden="true" />
              <span className="relative z-10">{t.inspection.methodCapture}</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={captureMethod === 'upload'}
              onClick={() => {
                stopCameraStream();
                setCameraState('idle');
                setCaptureMethod('upload');
                setImageError(null);
              }}
              className={`relative inline-flex items-center gap-2 rounded-md px-4 py-2 text-xs sm:text-sm font-medium transition-colors whitespace-nowrap ${
                captureMethod === 'upload'
                  ? 'text-[#17232D]'
                  : 'text-[#455563] hover:text-[#17232D]'
              }`}
            >
              {captureMethod === 'upload' && (
                <motion.span
                  layoutId={
                    effectiveReducedMotion
                      ? undefined
                      : `capture-method-pill-${variant}`
                  }
                  transition={{ type: 'spring', stiffness: 450, damping: 35 }}
                  className="absolute inset-0 rounded-md bg-[#FFFFFF] shadow-sm"
                />
              )}
              <ImagePlus className="relative z-10 h-4 w-4" aria-hidden="true" />
              <span className="relative z-10">{t.inspection.methodUpload}</span>
            </button>
          </div>

          {/* Direct Auto-Capture Toggle */}
          <button
            type="button"
            role="switch"
            aria-checked={autoCaptureEnabled}
            onClick={() => setAutoCaptureEnabled((prev) => !prev)}
            className={`inline-flex items-center gap-2 rounded-lg border px-3 py-2 text-xs font-medium transition-colors ${
              autoCaptureEnabled
                ? 'border-[#087E8B]/40 bg-[#087E8B]/10 text-[#087E8B]'
                : 'border-[#DCE3E8] bg-[#F2F5F7] text-[#647586]'
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{t.inspection.autoCaptureLabel}:</span>
            <span className="font-semibold">
              {autoCaptureEnabled ? 'ON' : 'OFF'}
            </span>
          </button>
        </div>

        <span className="text-xs text-[#647586]">
          {t.inspection.imageFormatNote}
        </span>
      </div>

      {imageError && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-lg border border-[#DC5454]/40 bg-[#DC5454]/8 px-4 py-3 text-xs sm:text-sm text-[#DC5454]"
        >
          <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
          <span>{imageError}</span>
        </div>
      )}

      {/* Centered Viewport / Preview Box */}
      <div className="mx-auto max-w-4xl">
        <div
          onDragOver={(e) => {
            if (!partImage) {
              e.preventDefault();
              setIsDraggingImage(true);
            }
          }}
          onDragLeave={() => setIsDraggingImage(false)}
          onDrop={(e) => {
            if (!partImage) {
              e.preventDefault();
              setIsDraggingImage(false);
              handleImageFileSelected(e.dataTransfer.files?.[0]);
            }
          }}
          className={`relative flex ${
            isQuick
              ? 'min-h-[300px] sm:min-h-[360px]'
              : 'min-h-[360px] sm:min-h-[440px]'
          } flex-col items-center justify-center overflow-hidden rounded-xl border bg-[#17232D] bg-cad-grid transition-colors ${
            isDraggingImage
              ? 'border-[#35D0BE] ring-2 ring-[#35D0BE]/30'
              : 'border-[#DCE3E8]'
          }`}
        >
          {/* Subtle CAD framing guide corners */}
          <div className="pointer-events-none absolute inset-4 z-20" aria-hidden="true">
            <span className="absolute left-0 top-0 h-4 w-4 border-l border-t border-[#35D0BE]/45" />
            <span className="absolute right-0 top-0 h-4 w-4 border-r border-t border-[#35D0BE]/45" />
            <span className="absolute bottom-0 left-0 h-4 w-4 border-b border-l border-[#35D0BE]/45" />
            <span className="absolute bottom-0 right-0 h-4 w-4 border-b border-r border-[#35D0BE]/45" />
          </div>

          {partImage ? (
            <>
              <div
                className={`relative z-10 flex ${
                  isQuick ? 'h-[300px] sm:h-[360px]' : 'h-[360px] sm:h-[440px]'
                } w-full items-center justify-center overflow-auto p-3`}
              >
                <motion.img
                  key={partImage.id}
                  initial={
                    effectiveReducedMotion
                      ? false
                      : { opacity: 0, scale: 0.98 }
                  }
                  animate={{ opacity: 1, scale: 1 }}
                  transition={{ duration: 0.25 }}
                  src={partImage.previewUrl}
                  alt="Captured physical part preview"
                  style={{
                    transform: `scale(${imageZoom})`,
                    transformOrigin: 'center center',
                  }}
                  className="max-h-full max-w-full object-contain transition-transform duration-150"
                />
              </div>
              <div className="absolute right-3 top-3 z-20 flex items-center gap-1 rounded-md border border-[#DCE3E8]/30 bg-[#17232D]/85 px-2 py-1 text-xs text-white backdrop-blur-xs">
                <button
                  type="button"
                  aria-label={t.inspection.zoomOutLabel}
                  disabled={imageZoom <= 1}
                  onClick={() =>
                    setImageZoom((z) =>
                      Math.max(1, Number((z - 0.25).toFixed(2))),
                    )
                  }
                  className="rounded p-1 hover:bg-white/10 disabled:opacity-40"
                >
                  <ZoomOut className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
                <span className="min-w-[42px] text-center font-mono text-[11px] tabular-nums">
                  {Math.round(imageZoom * 100)}%
                </span>
                <button
                  type="button"
                  aria-label={t.inspection.zoomInLabel}
                  disabled={imageZoom >= 2.5}
                  onClick={() =>
                    setImageZoom((z) =>
                      Math.min(2.5, Number((z + 0.25).toFixed(2))),
                    )
                  }
                  className="rounded p-1 hover:bg-white/10 disabled:opacity-40"
                >
                  <ZoomIn className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
                {imageZoom > 1 && (
                  <button
                    type="button"
                    aria-label={t.inspection.zoomResetLabel}
                    onClick={() => setImageZoom(1)}
                    className="ml-0.5 rounded p-1 text-[#35D0BE] hover:bg-white/10"
                  >
                    <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                )}
              </div>
            </>
          ) : captureMethod === 'camera' && cameraState === 'active' ? (
            <>
              <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                onLoadedMetadata={(e) => {
                  if (e.currentTarget.videoWidth > 0) {
                    setCameraStreamReady(true);
                  }
                }}
                onCanPlay={(e) => {
                  if (e.currentTarget.videoWidth > 0) {
                    setCameraStreamReady(true);
                  }
                }}
                className={`relative z-10 ${
                  isQuick ? 'h-[300px] sm:h-[360px]' : 'h-[360px] sm:h-[440px]'
                } w-full object-contain`}
              />
              {autoCountdown !== null && (
                <div className="absolute left-5 top-5 z-20 flex items-center gap-2 rounded-md border border-[#35D0BE]/50 bg-[#17232D]/90 px-3 py-1.5 text-xs font-medium text-[#35D0BE] backdrop-blur-xs">
                  <span className="h-2 w-2 rounded-full bg-[#35D0BE] animate-pulse" />
                  <span>
                    {t.inspection.autoCaptureCountdown} {autoCountdown}s...
                  </span>
                  <button
                    type="button"
                    onClick={() => setAutoCaptureEnabled(false)}
                    className="ml-1 underline text-[#DCE3E8] hover:text-white"
                  >
                    Manual
                  </button>
                </div>
              )}
            </>
          ) : (
            <div className="relative z-10 max-w-lg px-6 py-8 text-center">
              {captureMethod === 'camera' ? (
                <>
                  <div className="mx-auto flex h-13 w-13 items-center justify-center rounded-full border border-[#8495A5]/40 bg-[#263544] text-[#35D0BE]">
                    <Camera className="h-6 w-6" aria-hidden="true" />
                  </div>
                  {cameraState === 'requesting' && (
                    <p className="mt-4 text-sm text-[#DCE3E8]">
                      Requesting browser camera access...
                    </p>
                  )}
                  {cameraState === 'denied' && (
                    <p className="mt-4 text-sm text-[#F2F5F7]">
                      {t.inspection.cameraPermissionDenied}
                    </p>
                  )}
                  {cameraState === 'insecure_context' && (
                    <p className="mt-4 text-sm text-[#F2F5F7]">
                      {t.inspection.cameraInsecureContext}
                    </p>
                  )}
                  {cameraState === 'busy' && (
                    <p className="mt-4 text-sm text-[#F2F5F7]">
                      {t.inspection.cameraBusy}
                    </p>
                  )}
                  {(cameraState === 'unavailable' || cameraState === 'error') && (
                    <p className="mt-4 text-sm text-[#F2F5F7]">
                      {t.inspection.cameraUnavailable}
                    </p>
                  )}
                  {cameraState === 'idle' && (
                    <p className="mt-4 text-sm text-[#DCE3E8]">
                      {t.inspection.cameraIdleHelp}
                    </p>
                  )}
                  <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
                    <button
                      type="button"
                      onClick={startCamera}
                      className="inline-flex items-center gap-2 rounded-md bg-[#087E8B] px-4 py-2 text-xs font-semibold text-white hover:bg-[#066875]"
                    >
                      <Camera className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>
                        {cameraState === 'denied' ||
                        cameraState === 'unavailable' ||
                        cameraState === 'busy' ||
                        cameraState === 'insecure_context' ||
                        cameraState === 'error'
                          ? t.inspection.cameraRetryBtn
                          : t.inspection.cameraStartBtn}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => imageInputRef.current?.click()}
                      className="inline-flex items-center gap-2 rounded-md border border-[#8495A5]/40 bg-[#263544] px-4 py-2 text-xs font-medium text-[#F2F5F7] hover:border-[#35D0BE]"
                    >
                      <ImagePlus className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{t.inspection.uploadImageQuickBtn}</span>
                    </button>
                    <button
                      type="button"
                      onClick={handleCaptureSamplePhoto}
                      className="inline-flex items-center gap-2 rounded-md border border-[#35D0BE]/40 bg-[#1B2B38] px-4 py-2 text-xs font-medium text-[#35D0BE] hover:bg-[#223646]"
                    >
                      <Camera className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{t.inspection.useSampleImageBtn}</span>
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <div className="mx-auto flex h-13 w-13 items-center justify-center rounded-full border border-[#8495A5]/40 bg-[#263544] text-[#35D0BE]">
                    <ImagePlus className="h-6 w-6" aria-hidden="true" />
                  </div>
                  <p className="mt-4 text-sm text-[#DCE3E8]">
                    {t.inspection.imageFormatNote}
                  </p>
                  <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
                    <button
                      type="button"
                      onClick={() => imageInputRef.current?.click()}
                      className="inline-flex items-center gap-2 rounded-md bg-[#087E8B] px-4 py-2 text-xs font-semibold text-white hover:bg-[#066875]"
                    >
                      <ImagePlus className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{t.inspection.uploadImageBtn}</span>
                    </button>
                    <button
                      type="button"
                      onClick={handleCaptureSamplePhoto}
                      className="inline-flex items-center gap-2 rounded-md border border-[#35D0BE]/40 bg-[#1B2B38] px-4 py-2 text-xs font-medium text-[#35D0BE] hover:bg-[#223646]"
                    >
                      <Camera className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{t.inspection.useSampleImageBtn}</span>
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>

        {/* Hidden File Input (always available for Upload Image fallback) */}
        <input
          ref={imageInputRef}
          id={`part-image-input-${variant}`}
          type="file"
          accept=".jpg,.jpeg,.png,image/jpeg,image/png"
          className="hidden"
          onChange={(e) => handleImageFileSelected(e.target.files?.[0])}
        />

        {/* Controls Bar */}
        <div className="mt-5 flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-3">
            {partImage ? (
              <>
                <button
                  type="button"
                  onClick={() => {
                    handleRemoveImage();
                    startCamera();
                  }}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3.5 py-2 text-xs font-medium text-[#17232D] hover:border-[#087E8B]"
                >
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t.inspection.imageRetakeBtn}</span>
                </button>
                <button
                  type="button"
                  onClick={() => imageInputRef.current?.click()}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3.5 py-2 text-xs font-medium text-[#17232D] hover:border-[#087E8B]"
                >
                  <ImagePlus className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t.inspection.imageReplaceBtn}</span>
                </button>
                <button
                  type="button"
                  onClick={handleRemoveImage}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#FFFFFF] px-3.5 py-2 text-xs font-medium text-[#DC5454] hover:border-[#DC5454]"
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t.inspection.imageRemoveBtn}</span>
                </button>
              </>
            ) : captureMethod === 'camera' ? (
              <>
                {cameraState === 'active' ? (
                  <>
                    <button
                      type="button"
                      disabled={!cameraStreamReady}
                      onClick={captureFromCamera}
                      className="inline-flex items-center gap-2 rounded-md bg-[#087E8B] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#066875] disabled:opacity-60"
                    >
                      <Camera className="h-4 w-4" aria-hidden="true" />
                      <span>
                        {cameraStreamReady
                          ? t.inspection.cameraCaptureBtn
                          : t.inspection.cameraWarmingBtn}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        stopCameraStream();
                        setCameraState('idle');
                      }}
                      className="rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-4 py-2.5 text-xs font-medium text-[#455563]"
                    >
                      {t.inspection.cameraStopBtn}
                    </button>
                  </>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={startCamera}
                      className="inline-flex items-center gap-2 rounded-md bg-[#087E8B] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#066875]"
                    >
                      <Camera className="h-4 w-4" aria-hidden="true" />
                      <span>
                        {cameraState === 'denied' ||
                        cameraState === 'unavailable' ||
                        cameraState === 'busy' ||
                        cameraState === 'insecure_context' ||
                        cameraState === 'error'
                          ? t.inspection.cameraRetryBtn
                          : t.inspection.cameraStartBtn}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => imageInputRef.current?.click()}
                      className="inline-flex items-center gap-2 rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-4 py-2.5 text-sm font-medium text-[#17232D] hover:border-[#087E8B]"
                    >
                      <ImagePlus className="h-4 w-4" aria-hidden="true" />
                      <span>{t.inspection.uploadImageQuickBtn}</span>
                    </button>
                  </>
                )}
              </>
            ) : (
              <button
                type="button"
                onClick={() => imageInputRef.current?.click()}
                className="inline-flex items-center gap-2 rounded-md bg-[#087E8B] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#066875]"
              >
                <ImagePlus className="h-4 w-4" aria-hidden="true" />
                <span>{t.inspection.uploadImageBtn}</span>
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={!partImage}
              onClick={onContinueToInspection}
              className="inline-flex items-center gap-2 rounded-md bg-[#087E8B] px-6 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#066875] disabled:cursor-not-allowed disabled:bg-[#AAB6C0]"
            >
              <span>{t.inspection.continueBtn}</span>
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        {partImage && (
          <p className="mt-2 text-xs text-[#647586] font-mono tabular-nums">
            {partImage.fileName} · {formatBytes(partImage.fileSizeBytes)}
          </p>
        )}
      </div>
    </section>
  );
};
