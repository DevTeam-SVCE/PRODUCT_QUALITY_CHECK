import React, { useEffect, useState } from 'react';
import { RotateCcw } from 'lucide-react';
import { FLANGE_GEOMETRY_SPEC, holePolarToXY } from '../3d/flangeGeometrySpec';
import { FeatureStatusIndicator, VerdictIndicator } from '../ui/StatusBadge';
import type { CoreFeatureStatus } from '../../types/inspection';

interface ScanFeatureRow {
  id: string;
  label: string;
  detail: string;
  badgeTag: string;
  status: CoreFeatureStatus;
  scanThreshold: number; // 0..1 vertical sweep fraction
  svgX: number;
  svgY: number;
  calloutOffsetX: number;
  calloutOffsetY: number;
}

const CX = 160;
const CY = 155;
const SCALE = 58;

function holeSvg(angleDeg: number, radiusRatio: number) {
  const pt = holePolarToXY(angleDeg, FLANGE_GEOMETRY_SPEC.outerRadius * radiusRatio);
  return {
    x: CX + pt.x * SCALE,
    y: CY - pt.y * SCALE,
  };
}

const ph11 = holeSvg(151, 0.89);
const ph14 = holeSvg(223, 0.89);
const ph18 = holeSvg(273, 0.89);
const ph3 = holeSvg(19, 0.89);

const SCAN_FEATURES: ScanFeatureRow[] = [
  {
    id: 'rim',
    label: 'OUTER BOUNDARY + NOTCH',
    detail: 'Circular rim + indexing notch',
    badgeTag: 'RIM · OK',
    status: 'OK',
    scanThreshold: 0.16,
    svgX: CX,
    svgY: CY - FLANGE_GEOMETRY_SPEC.outerRadius * SCALE,
    calloutOffsetX: -72,
    calloutOffsetY: -22,
  },
  {
    id: 'bore',
    label: 'CENTRAL BORE',
    detail: 'Through-bore concentric datum',
    badgeTag: 'BORE · OK',
    status: 'OK',
    scanThreshold: 0.45,
    svgX: CX,
    svgY: CY,
    calloutOffsetX: 28,
    calloutOffsetY: -10,
  },
  {
    id: 'cluster1',
    label: 'SECTOR 1 HOLES (PH-01–PH-06)',
    detail: 'Bolt-circle pitch verified (demo)',
    badgeTag: 'PH1–PH6 · OK',
    status: 'OK',
    scanThreshold: 0.28,
    svgX: ph3.x,
    svgY: ph3.y,
    calloutOffsetX: 18,
    calloutOffsetY: -20,
  },
  {
    id: 'ph11',
    label: 'SMALL RIM HOLE PH-11 (SOFT WALL)',
    detail: 'Soft chamfer edge · uncertainty widened',
    badgeTag: 'PH-11 · DETECTED',
    status: 'DETECTED',
    scanThreshold: 0.78,
    svgX: ph11.x,
    svgY: ph11.y,
    calloutOffsetX: 16,
    calloutOffsetY: 8,
  },
  {
    id: 'ph14',
    label: 'HOLE PH-14 (OVERSIZE)',
    detail: 'Exceeds demo deviation band',
    badgeTag: 'PH-14 · DEVIATES',
    status: 'DEVIATES',
    scanThreshold: 0.71,
    svgX: ph14.x,
    svgY: ph14.y,
    calloutOffsetX: -124,
    calloutOffsetY: 8,
  },
  {
    id: 'ph18',
    label: 'HOLE PH-18 (OCCLUDED)',
    detail: 'Not detected at coordinate',
    badgeTag: 'PH-18 · MISSING',
    status: 'MISSING',
    scanThreshold: 0.52,
    svgX: ph18.x,
    svgY: ph18.y,
    calloutOffsetX: -128,
    calloutOffsetY: -12,
  },
  {
    id: 'ring1',
    label: 'CONCENTRIC STEPPED RING',
    detail: 'Hidden under flange shoulder',
    badgeTag: 'RING-1 · NOT MEASURED',
    status: 'NOT MEASURED',
    scanThreshold: 0.62,
    svgX: CX + 40,
    svgY: CY + 42,
    calloutOffsetX: 12,
    calloutOffsetY: 12,
  },
];

const STATUS_COLOR_HEX: Record<CoreFeatureStatus, string> = {
  OK: '#16A36A',
  DETECTED: '#A4B83D',
  DEVIATES: '#DC5454',
  MISSING: '#C44E91',
  'NOT MEASURED': '#8495A5',
};

interface MachineVisionScanSectionProps {
  reducedMotion: boolean;
}

export const MachineVisionScanSection: React.FC<MachineVisionScanSectionProps> = ({
  reducedMotion,
}) => {
  const [scanProgress, setScanProgress] = useState(reducedMotion ? 1 : 0);
  const [selectedFeatureId, setSelectedFeatureId] = useState<string | null>(null);
  const [replayNonce, setReplayNonce] = useState(0);

  useEffect(() => {
    if (reducedMotion) {
      setScanProgress(1);
      return;
    }
    let raf = 0;
    const start = performance.now();
    const sweepMs = 5200;
    const pauseMs = 1500;
    const totalMs = sweepMs + pauseMs;

    const tick = (now: number) => {
      const elapsed = (now - start) % totalMs;
      const p = elapsed < sweepMs ? elapsed / sweepMs : 1;
      setScanProgress(Number(p.toFixed(3)));
      raf = window.requestAnimationFrame(tick);
    };
    raf = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(raf);
  }, [reducedMotion, replayNonce]);

  const checkedCount = SCAN_FEATURES.filter((f) => scanProgress >= f.scanThreshold).length;
  const beamY = 25 + scanProgress * 260;

  const notchStartRad = ((FLANGE_GEOMETRY_SPEC.notchStartDeg - 90) * Math.PI) / 180;
  const notchEndRad = ((FLANGE_GEOMETRY_SPEC.notchEndDeg - 90) * Math.PI) / 180;
  const outerR = FLANGE_GEOMETRY_SPEC.outerRadius * SCALE;
  const rimInnerR = FLANGE_GEOMETRY_SPEC.rimInnerRadius * SCALE;
  const hubOuterR = FLANGE_GEOMETRY_SPEC.channelInnerRadius * SCALE;
  const boreR = FLANGE_GEOMETRY_SPEC.centralBoreRadius * SCALE;

  const nx1 = CX + Math.cos(notchStartRad) * (outerR + 1.5);
  const ny1 = CY + Math.sin(notchStartRad) * (outerR + 1.5);
  const nx2 = CX + Math.cos(notchEndRad) * (outerR + 1.5);
  const ny2 = CY + Math.sin(notchEndRad) * (outerR + 1.5);
  const nix1 = CX + Math.cos(notchStartRad) * rimInnerR;
  const niy1 = CY + Math.sin(notchStartRad) * rimInnerR;
  const nix2 = CX + Math.cos(notchEndRad) * rimInnerR;
  const niy2 = CY + Math.sin(notchEndRad) * rimInnerR;
  const notchCutPath = `M ${nx1} ${ny1} A ${outerR + 1.5} ${outerR + 1.5} 0 0 1 ${nx2} ${ny2} L ${nix2} ${niy2} A ${rimInnerR} ${rimInnerR} 0 0 0 ${nix1} ${niy1} Z`;

  return (
    <section
      id="feature-scanning"
      className="mx-auto max-w-7xl px-4 pb-16 sm:px-6 lg:px-8"
    >
      <div className="max-w-3xl" data-gsap-fade>
        <h2 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-[#17232D] text-balance">
          Machine-Vision Feature Scanning
        </h2>
        <p className="mt-2 text-sm sm:text-base leading-relaxed text-[#455563]">
          A top-down sweep illuminates part boundaries, fits circles and hole patterns, evaluates
          guard-band uncertainty, and assigns verified feature statuses.
        </p>
      </div>

      <div
        data-gsap-fade
        className="mt-8 overflow-hidden rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] shadow-[0_8px_24px_rgba(23,35,45,0.05)]"
      >
        {/* Top Banner */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#DCE3E8] bg-[#F8FAFC] px-4 py-2.5 text-[11px] font-mono">
          <span className="font-semibold tracking-wider text-[#17232D]">
            SCAN SIMULATION · CIRCULAR FLANGE · ILLUSTRATIVE DEMO DATA
          </span>
          <span className="tracking-wider text-[#087E8B]">
            POINT-TO-POINT LASER PROBE · 5 EXPLICIT STATUSES
          </span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12">
          {/* Left: Dark Laser Sweep Viewport */}
          <div className="relative flex min-h-[440px] flex-col justify-between bg-[#17232D] bg-cad-grid p-4 lg:col-span-7">
            <div className="flex items-center justify-between gap-2 border-b border-white/10 pb-2.5 text-[11px] font-mono">
              <span className="text-[#35D0BE]">
                MACHINE-VISION LASER SWEEP · ALL 5 EXPLICIT STATUSES
              </span>
              <button
                type="button"
                onClick={() => {
                  setSelectedFeatureId(null);
                  setReplayNonce((n) => n + 1);
                }}
                className="inline-flex items-center gap-1.5 rounded border border-white/15 bg-[#0F1821] px-2.5 py-1 text-[11px] text-[#DCE3E8] hover:border-[#35D0BE] hover:text-[#35D0BE] transition-colors whitespace-nowrap"
              >
                <RotateCcw className="h-3 w-3" aria-hidden="true" />
                <span>Replay</span>
              </button>
            </div>

            <div className="relative my-2 flex flex-1 items-center justify-center">
              <svg
                viewBox="0 0 340 310"
                className="w-full max-w-[410px]"
                aria-label="Top-down laser sweep across circular machined flange features"
              >
                <defs>
                  <linearGradient id="laserGlow" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#35D0BE" stopOpacity="0" />
                    <stop offset="50%" stopColor="#35D0BE" stopOpacity="0.32" />
                    <stop offset="100%" stopColor="#35D0BE" stopOpacity="0" />
                  </linearGradient>
                </defs>

                {/* Base Circular Flange Geometry */}
                <circle cx={CX} cy={CY} r={outerR} fill="#667686" stroke="#8495A5" strokeWidth="1.5" />
                <path d={notchCutPath} fill="#17232D" />
                <circle cx={CX} cy={CY} r={rimInnerR} fill="#3B4957" />
                <circle cx={CX} cy={CY} r={hubOuterR} fill="#8797A7" />
                <circle cx={CX} cy={CY} r={boreR} fill="#17232D" />

                {/* 19 Peripheral Holes + 3 Internal Pocket Holes */}
                {FLANGE_GEOMETRY_SPEC.peripheralHoles.map((h) => {
                  const pt = holePolarToXY(
                    h.angleDeg,
                    FLANGE_GEOMETRY_SPEC.outerRadius * h.radiusRatio,
                  );
                  const hx = CX + pt.x * SCALE;
                  const hy = CY - pt.y * SCALE;
                  const scanned = scanProgress >= 0.9 || hy <= beamY + 4;
                  let ringColor = '#16A36A';
                  if (h.id === 'PH-11') ringColor = '#A4B83D';
                  if (h.id === 'PH-14') ringColor = '#DC5454';
                  if (h.id === 'PH-18') ringColor = '#C44E91';

                  return (
                    <g key={h.id}>
                      <circle cx={hx} cy={hy} r={h.holeRadius * SCALE} fill="#17232D" />
                      {scanned && (
                        <circle
                          cx={hx}
                          cy={hy}
                          r={h.holeRadius * SCALE + 2}
                          fill="none"
                          stroke={ringColor}
                          strokeWidth={h.id === 'PH-14' || h.id === 'PH-18' ? 2 : 1.3}
                        />
                      )}
                    </g>
                  );
                })}

                {FLANGE_GEOMETRY_SPEC.internalPocketHoles.map((h) => {
                  const pt = holePolarToXY(
                    h.angleDeg,
                    FLANGE_GEOMETRY_SPEC.outerRadius * h.radiusRatio,
                  );
                  const hx = CX + pt.x * SCALE;
                  const hy = CY - pt.y * SCALE;
                  return <circle key={h.id} cx={hx} cy={hy} r={h.holeRadius * SCALE} fill="#17232D" />;
                })}

                {/* Outer Rim + Bore Status Rings when Swept */}
                {scanProgress >= 0.16 && (
                  <circle
                    cx={CX}
                    cy={CY}
                    r={outerR + 3}
                    fill="none"
                    stroke="#16A36A"
                    strokeWidth="1.5"
                    strokeOpacity="0.85"
                  />
                )}
                {scanProgress >= 0.45 && (
                  <circle
                    cx={CX}
                    cy={CY}
                    r={boreR + 2}
                    fill="none"
                    stroke="#16A36A"
                    strokeWidth="1.8"
                  />
                )}
                {scanProgress >= 0.62 && (
                  <circle
                    cx={CX}
                    cy={CY}
                    r={(rimInnerR + hubOuterR) / 2}
                    fill="none"
                    stroke="#8495A5"
                    strokeWidth="1.3"
                    strokeDasharray="4 4"
                  />
                )}

                {/* Descending Cyan Laser Sweep Beam */}
                {scanProgress < 0.99 && (
                  <g>
                    <rect
                      x="20"
                      y={beamY - 14}
                      width="300"
                      height="28"
                      fill="url(#laserGlow)"
                    />
                    <line
                      x1="20"
                      y1={beamY}
                      x2="320"
                      y2={beamY}
                      stroke="#35D0BE"
                      strokeWidth="2"
                    />
                  </g>
                )}

                {/* Popping Feature Callout Badges */}
                {SCAN_FEATURES.map((feat) => {
                  const visible = scanProgress >= feat.scanThreshold || selectedFeatureId === feat.id;
                  if (!visible) return null;
                  const isSelected = selectedFeatureId === feat.id;
                  const color = STATUS_COLOR_HEX[feat.status];
                  const bx = Math.max(8, Math.min(205, feat.svgX + feat.calloutOffsetX));
                  const by = Math.max(10, Math.min(282, feat.svgY + feat.calloutOffsetY));
                  return (
                    <g key={`callout-${feat.id}`}>
                      <line
                        x1={feat.svgX}
                        y1={feat.svgY}
                        x2={bx + 50}
                        y2={by + 10}
                        stroke={color}
                        strokeWidth={isSelected ? '1.8' : '1'}
                        strokeOpacity="0.85"
                      />
                      <rect
                        x={bx}
                        y={by}
                        width="118"
                        height="20"
                        rx="4"
                        fill="#0F1821"
                        stroke={color}
                        strokeWidth={isSelected ? '1.8' : '1'}
                      />
                      <circle cx={bx + 9} cy={by + 10} r="3" fill={color} />
                      <text
                        x={bx + 17}
                        y={by + 13}
                        fill="#F2F5F7"
                        fontSize="8.5"
                        fontFamily="JetBrains Mono, monospace"
                        fontWeight="600"
                      >
                        {feat.badgeTag}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/10 pt-2.5 text-[11px] font-mono">
              <span className="text-[#8495A5]">OUTLINE · HOLES · NOTCHES · RINGS</span>
              <span className="text-[#35D0BE]">DEMO GUARD-BAND SIMULATION</span>
            </div>
          </div>

          {/* Right: White Feature Inspection Readouts Panel */}
          <div className="flex flex-col justify-between border-t border-[#DCE3E8] bg-[#FFFFFF] p-5 lg:col-span-5 lg:border-t-0 lg:border-l">
            <div>
              <div className="flex items-center justify-between gap-2">
                <h3 className="font-display text-base font-bold text-[#17232D]">
                  Feature Inspection Readouts (Demo)
                </h3>
                <span className="font-mono text-xs text-[#647586] tabular-nums">
                  {checkedCount}/7 checked
                </span>
              </div>

              <div className="mt-4 space-y-2">
                {SCAN_FEATURES.map((feat) => {
                  const isChecked = scanProgress >= feat.scanThreshold;
                  const isFocused = selectedFeatureId === feat.id;
                  return (
                    <button
                      key={feat.id}
                      type="button"
                      onClick={() =>
                        setSelectedFeatureId((cur) => (cur === feat.id ? null : feat.id))
                      }
                      className={`flex w-full items-center justify-between gap-3 rounded-lg border px-3.5 py-2.5 text-left transition-colors ${
                        isFocused
                          ? 'border-[#087E8B] bg-[#087E8B]/8'
                          : isChecked
                            ? 'border-[#DCE3E8] bg-[#F2F5F7]'
                            : 'border-[#DCE3E8]/70 bg-[#FFFFFF] opacity-75'
                      }`}
                    >
                      <div className="min-w-0">
                        <p className="truncate font-mono text-xs font-semibold text-[#17232D]">
                          {feat.label}
                        </p>
                        <p className="mt-0.5 truncate text-[11px] text-[#647586]">{feat.detail}</p>
                      </div>
                      <FeatureStatusIndicator status={feat.status} />
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="mt-5 flex items-center justify-between border-t border-[#DCE3E8] pt-4">
              <span className="text-xs font-medium text-[#455563]">Simulated Verdict</span>
              <VerdictIndicator verdict="MISMATCH" />
            </div>
          </div>
        </div>
      </div>
    </section>
  );
};
