import React, { useEffect, useState } from 'react';
import { Pause, Play, RotateCcw } from 'lucide-react';
import { FLANGE_GEOMETRY_SPEC, holePolarToXY } from '../3d/flangeGeometrySpec';

interface AlignmentStageDef {
  id: number;
  num: string;
  title: string;
  description: string;
  rotDeg: number;
  scale: number;
  keystonePct: number;
  mirrorX: number;
  offsetX: number;
  offsetY: number;
  locked: boolean;
}

const ALIGNMENT_STAGES: AlignmentStageDef[] = [
  {
    id: 1,
    num: '01',
    title: 'Reference Read & Side Identification',
    description:
      'Reads nominal bore, outer rim, indexing notch, and 19 peripheral hole coordinates.',
    rotDeg: -14.2,
    scale: 1.09,
    keystonePct: 2.8,
    mirrorX: 1,
    offsetX: 28,
    offsetY: -18,
    locked: false,
  },
  {
    id: 2,
    num: '02',
    title: 'Rotation & Scale Fit',
    description:
      'Rotates and scales CAD contour uniformly to lock outer rim and datum center.',
    rotDeg: -5.4,
    scale: 1.02,
    keystonePct: 1.4,
    mirrorX: 1,
    offsetX: 9,
    offsetY: -5,
    locked: false,
  },
  {
    id: 3,
    num: '03',
    title: 'Opposite-Face Mirror Check',
    description:
      'Tests mirrored orientation (scaleX -1) to detect flipped shop-floor parts.',
    rotDeg: 1.8,
    scale: 1.005,
    keystonePct: 0.9,
    mirrorX: -0.96,
    offsetX: -4,
    offsetY: 3,
    locked: false,
  },
  {
    id: 4,
    num: '04',
    title: 'Perspective Correction',
    description:
      'Compensates camera tilt keystone using hole-pair and rim projective fit.',
    rotDeg: 0.4,
    scale: 1.001,
    keystonePct: 0.3,
    mirrorX: 1,
    offsetX: 2,
    offsetY: 1,
    locked: false,
  },
  {
    id: 5,
    num: '05',
    title: 'Feature Overlay & Marker Alignment',
    description:
      'Locks expected CAD drawing wireframes and datum markers onto every physical feature.',
    rotDeg: 0.0,
    scale: 1.0,
    keystonePct: 0.0,
    mirrorX: 1,
    offsetX: 0,
    offsetY: 0,
    locked: true,
  },
];

interface AlignmentSequenceSectionProps {
  reducedMotion: boolean;
}

export const AlignmentSequenceSection: React.FC<AlignmentSequenceSectionProps> = ({
  reducedMotion,
}) => {
  const [stageIndex, setStageIndex] = useState(0);
  const [playing, setPlaying] = useState(!reducedMotion);
  const [cycleTick, setCycleTick] = useState(0);

  useEffect(() => {
    if (reducedMotion) {
      setPlaying(false);
      setStageIndex(4);
    }
  }, [reducedMotion]);

  useEffect(() => {
    if (!playing || reducedMotion) return;
    const timer = window.setInterval(() => {
      setStageIndex((prev) => (prev + 1) % ALIGNMENT_STAGES.length);
    }, 1850);
    return () => window.clearInterval(timer);
  }, [playing, reducedMotion, cycleTick]);

  const activeStage = ALIGNMENT_STAGES[stageIndex];

  const handleReplay = () => {
    setStageIndex(0);
    setPlaying(true);
    setCycleTick((c) => c + 1);
  };

  // Precompute flange SVG coordinates centered at (160, 145) with scale 52
  const cx = 160;
  const cy = 145;
  const scale = 52;
  const outerR = FLANGE_GEOMETRY_SPEC.outerRadius * scale;
  const rimInnerR = FLANGE_GEOMETRY_SPEC.rimInnerRadius * scale;
  const hubOuterR = FLANGE_GEOMETRY_SPEC.channelInnerRadius * scale;
  const boreR = FLANGE_GEOMETRY_SPEC.centralBoreRadius * scale;

  const notchStartRad = ((FLANGE_GEOMETRY_SPEC.notchStartDeg - 90) * Math.PI) / 180;
  const notchEndRad = ((FLANGE_GEOMETRY_SPEC.notchEndDeg - 90) * Math.PI) / 180;
  const nx1 = cx + Math.cos(notchStartRad) * (outerR + 1.5);
  const ny1 = cy + Math.sin(notchStartRad) * (outerR + 1.5);
  const nx2 = cx + Math.cos(notchEndRad) * (outerR + 1.5);
  const ny2 = cy + Math.sin(notchEndRad) * (outerR + 1.5);
  const nix1 = cx + Math.cos(notchStartRad) * rimInnerR;
  const niy1 = cy + Math.sin(notchStartRad) * rimInnerR;
  const nix2 = cx + Math.cos(notchEndRad) * rimInnerR;
  const niy2 = cy + Math.sin(notchEndRad) * rimInnerR;

  const notchCutPath = `M ${nx1} ${ny1} A ${outerR + 1.5} ${outerR + 1.5} 0 0 1 ${nx2} ${ny2} L ${nix2} ${niy2} A ${rimInnerR} ${rimInnerR} 0 0 0 ${nix1} ${niy1} Z`;

  return (
    <section
      id="alignment-sequence"
      className="mx-auto max-w-7xl px-4 py-14 sm:px-6 sm:py-16 lg:px-8"
    >
      <div className="max-w-3xl" data-gsap-fade>
        <h2 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-[#17232D] text-balance">
          Model-to-Photo Alignment
        </h2>
        <p className="mt-2 text-sm sm:text-base leading-relaxed text-[#455563]">
          Watch how a STEP reference model rotates, scales, mirrors for opposite faces, and applies
          perspective correction before snapping feature markers onto the physical part.
        </p>
      </div>

      <div
        data-gsap-fade
        className="mt-8 overflow-hidden rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] shadow-[0_8px_24px_rgba(23,35,45,0.05)]"
      >
        {/* Top Sequence Banner */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#DCE3E8] bg-[#F8FAFC] px-4 py-2.5 text-[11px] font-mono">
          <span className="font-semibold tracking-wider text-[#17232D]">
            CAD ALIGNMENT SEQUENCE · CIRCULAR 19-HOLE FLANGE (ILLUSTRATIVE DEMO)
          </span>
          <span className="tracking-wider text-[#087E8B] tabular-nums">
            STAGE {activeStage.id} OF 5 · SPRING KINEMATICS
          </span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12">
          {/* Left: Dark CAD Schematic & Transform Target Canvas */}
          <div className="relative flex min-h-[420px] flex-col justify-between bg-[#17232D] bg-cad-grid p-4 lg:col-span-7">
            {/* Top Telemetry Bar */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-2.5 text-[11px] font-mono">
              <span className="text-[#35D0BE]">
                DRAWING → FLANGE ALIGNMENT · 19 PERIPHERAL HOLES
              </span>
              <span className="text-[#DCE3E8] tabular-nums">
                ROT {activeStage.rotDeg.toFixed(1)}° · SCL {activeStage.scale.toFixed(3)}× · KST{' '}
                {activeStage.keystonePct.toFixed(1)}%
              </span>
            </div>

            {/* Center Split: SECTION A-A Blueprint + Live Alignment Target */}
            <div className="my-4 grid flex-1 grid-cols-1 items-center gap-4 sm:grid-cols-12">
              {/* Left Orthographic Blueprint Card */}
              <div className="flex h-full flex-col justify-between rounded-lg border border-white/10 bg-[#101922]/90 p-3 text-[10px] font-mono text-[#8495A5] sm:col-span-4">
                <div>
                  <p className="text-[#35D0BE]">SECTION A-A</p>
                  <svg
                    viewBox="0 0 120 145"
                    className="mt-2 w-full"
                    aria-label="Section A-A orthographic cross section schematic"
                  >
                    {/* Cross-section bars */}
                    <rect
                      x="18"
                      y="18"
                      width="14"
                      height="32"
                      fill="none"
                      stroke="#35D0BE"
                      strokeOpacity="0.65"
                      strokeWidth="1"
                    />
                    <rect
                      x="32"
                      y="24"
                      width="56"
                      height="16"
                      fill="none"
                      stroke="#8495A5"
                      strokeOpacity="0.6"
                      strokeWidth="1"
                    />
                    <rect
                      x="88"
                      y="18"
                      width="14"
                      height="32"
                      fill="none"
                      stroke="#35D0BE"
                      strokeOpacity="0.65"
                      strokeWidth="1"
                    />
                    <line
                      x1="60"
                      y1="10"
                      x2="60"
                      y2="58"
                      stroke="#35D0BE"
                      strokeDasharray="3 2"
                      strokeOpacity="0.5"
                    />
                    {/* Plan wireframe thumbnail */}
                    <circle
                      cx="60"
                      cy="100"
                      r="34"
                      fill="none"
                      stroke="#35D0BE"
                      strokeOpacity="0.55"
                      strokeWidth="1"
                    />
                    <circle
                      cx="60"
                      cy="100"
                      r="25"
                      fill="none"
                      stroke="#8495A5"
                      strokeOpacity="0.55"
                      strokeWidth="1"
                      strokeDasharray="2 2"
                    />
                    <circle
                      cx="60"
                      cy="100"
                      r="9"
                      fill="none"
                      stroke="#35D0BE"
                      strokeOpacity="0.7"
                      strokeWidth="1"
                    />
                  </svg>
                </div>
                <div className="space-y-1 border-t border-white/10 pt-2">
                  <p className="font-semibold text-[#DCE3E8]">CIRCULAR FLANGE</p>
                  <p>19 HOLES · 1 BORE</p>
                  <div className="mt-2 flex items-center justify-between">
                    <span>ALIGN</span>
                    <span className="text-[#35D0BE]">
                      {activeStage.locked ? 'LOCKED' : 'ACTIVE'}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span>MIRROR</span>
                    <span className="text-[#DCE3E8]">
                      {activeStage.mirrorX < 0 ? 'FLIP CHECK' : 'FRONT'}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span>PATTERN</span>
                    <span className="text-[#DCE3E8]">3-SECTOR</span>
                  </div>
                </div>
              </div>

              {/* Right Physical Flange + Animated CAD Wireframe Overlay */}
              <div className="relative flex flex-col items-center justify-center rounded-lg border border-white/10 bg-[#101922]/60 p-3 sm:col-span-8">
                <p className="mb-1 font-mono text-[10px] tracking-wider text-[#8495A5]">
                  ILLUSTRATIVE ALIGN FIT · 19 HOLES
                </p>
                <svg
                  viewBox="0 0 320 290"
                  className="w-full max-w-[330px]"
                  aria-label="Animated CAD wireframe alignment onto circular machined flange"
                >
                  <defs>
                    <radialGradient id="alignFlangeMetal" cx="42%" cy="38%" r="65%">
                      <stop offset="0%" stopColor="#DCE3EA" />
                      <stop offset="55%" stopColor="#9DAAB7" />
                      <stop offset="100%" stopColor="#6D7C8B" />
                    </radialGradient>
                  </defs>

                  {/* Physical Machined Flange Target (Static Reference Subject) */}
                  <g>
                    <circle cx={cx} cy={cy} r={outerR} fill="url(#alignFlangeMetal)" />
                    <path d={notchCutPath} fill="#121D27" />
                    <circle cx={cx} cy={cy} r={rimInnerR} fill="#627180" />
                    <circle cx={cx} cy={cy} r={hubOuterR} fill="#C6D0DA" />
                    <circle cx={cx} cy={cy} r={boreR} fill="#121D27" />

                    {FLANGE_GEOMETRY_SPEC.peripheralHoles.map((h) => {
                      const pt = holePolarToXY(
                        h.angleDeg,
                        FLANGE_GEOMETRY_SPEC.outerRadius * h.radiusRatio,
                      );
                      return (
                        <circle
                          key={h.id}
                          cx={cx + pt.x * scale}
                          cy={cy - pt.y * scale}
                          r={h.holeRadius * scale}
                          fill="#121D27"
                        />
                      );
                    })}
                    {FLANGE_GEOMETRY_SPEC.internalPocketHoles.map((h) => {
                      const pt = holePolarToXY(
                        h.angleDeg,
                        FLANGE_GEOMETRY_SPEC.outerRadius * h.radiusRatio,
                      );
                      return (
                        <circle
                          key={h.id}
                          cx={cx + pt.x * scale}
                          cy={cy - pt.y * scale}
                          r={h.holeRadius * scale}
                          fill="#121D27"
                        />
                      );
                    })}
                  </g>

                  {/* Animated CAD Wireframe & Feature Markers Overlay */}
                  <g
                    style={{
                      transformOrigin: `${cx}px ${cy}px`,
                      transform: `translate(${activeStage.offsetX}px, ${activeStage.offsetY}px) rotate(${activeStage.rotDeg}deg) scale(${activeStage.scale * activeStage.mirrorX}, ${activeStage.scale}) skewX(${activeStage.keystonePct * 0.9}deg)`,
                      transition: reducedMotion
                        ? 'none'
                        : 'transform 680ms cubic-bezier(0.22, 1, 0.36, 1)',
                    }}
                  >
                    {/* Outer CAD Wireframe Ring & Datum Crosshairs */}
                    <circle
                      cx={cx}
                      cy={cy}
                      r={outerR + 2}
                      fill="none"
                      stroke={activeStage.locked ? '#16A36A' : '#35D0BE'}
                      strokeWidth="1.6"
                      strokeDasharray={activeStage.locked ? undefined : '6 4'}
                    />
                    <circle
                      cx={cx}
                      cy={cy}
                      r={rimInnerR}
                      fill="none"
                      stroke="#35D0BE"
                      strokeWidth="1.1"
                      strokeOpacity="0.85"
                    />
                    <circle
                      cx={cx}
                      cy={cy}
                      r={boreR + 1}
                      fill="none"
                      stroke={activeStage.locked ? '#16A36A' : '#35D0BE'}
                      strokeWidth="1.6"
                    />
                    <line
                      x1={cx - outerR - 14}
                      y1={cy}
                      x2={cx + outerR + 14}
                      y2={cy}
                      stroke="#35D0BE"
                      strokeOpacity="0.45"
                      strokeDasharray="4 4"
                    />
                    <line
                      x1={cx}
                      y1={cy - outerR - 14}
                      x2={cx}
                      y2={cy + outerR + 14}
                      stroke="#35D0BE"
                      strokeOpacity="0.45"
                      strokeDasharray="4 4"
                    />

                    {/* Expected Hole Wireframe Circles */}
                    {FLANGE_GEOMETRY_SPEC.peripheralHoles.map((h) => {
                      const pt = holePolarToXY(
                        h.angleDeg,
                        FLANGE_GEOMETRY_SPEC.outerRadius * h.radiusRatio,
                      );
                      return (
                        <circle
                          key={`cad-${h.id}`}
                          cx={cx + pt.x * scale}
                          cy={cy - pt.y * scale}
                          r={h.holeRadius * scale + 2.2}
                          fill="none"
                          stroke={activeStage.locked ? '#35D0BE' : '#73E7D9'}
                          strokeWidth="1.25"
                        />
                      );
                    })}
                    {FLANGE_GEOMETRY_SPEC.internalPocketHoles.map((h) => {
                      const pt = holePolarToXY(
                        h.angleDeg,
                        FLANGE_GEOMETRY_SPEC.outerRadius * h.radiusRatio,
                      );
                      return (
                        <circle
                          key={`cad-${h.id}`}
                          cx={cx + pt.x * scale}
                          cy={cy - pt.y * scale}
                          r={h.holeRadius * scale + 2.2}
                          fill="none"
                          stroke="#35D0BE"
                          strokeWidth="1.2"
                        />
                      );
                    })}
                  </g>
                </svg>
              </div>
            </div>

            {/* Bottom CAD Telemetry Strip */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/10 pt-2.5 text-[11px] font-mono">
              <span className="text-[#8495A5]">OUTLINE · HOLE-PAIR · PROJECTIVE FIT</span>
              <span
                className={`font-semibold ${
                  activeStage.locked ? 'text-[#35D0BE]' : 'text-[#DCE3E8]'
                }`}
              >
                {activeStage.locked ? 'FEATURE MARKERS ALIGNED' : 'SOLVING TRANSFORM...'}
              </span>
            </div>
          </div>

          {/* Right: 5-Stage Interactive Controller */}
          <div className="flex flex-col justify-between border-t border-[#DCE3E8] bg-[#FFFFFF] p-5 lg:col-span-5 lg:border-t-0 lg:border-l">
            <div>
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-xs font-semibold tracking-wider text-[#647586] tabular-nums">
                  STAGE {activeStage.id} OF 5
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setPlaying((p) => !p)}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-2.5 py-1 text-xs font-medium text-[#17232D] hover:border-[#087E8B] hover:text-[#087E8B] transition-colors whitespace-nowrap"
                  >
                    {playing ? (
                      <>
                        <Pause className="h-3 w-3" aria-hidden="true" />
                        <span>Pause</span>
                      </>
                    ) : (
                      <>
                        <Play className="h-3 w-3" aria-hidden="true" />
                        <span>Resume</span>
                      </>
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={handleReplay}
                    aria-label="Replay alignment sequence"
                    className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#FFFFFF] px-2.5 py-1 text-xs font-medium text-[#455563] hover:border-[#087E8B] hover:text-[#087E8B] transition-colors whitespace-nowrap"
                  >
                    <RotateCcw className="h-3 w-3" aria-hidden="true" />
                    <span>Replay</span>
                  </button>
                </div>
              </div>

              <div className="mt-4 space-y-2.5">
                {ALIGNMENT_STAGES.map((st, idx) => {
                  const isActive = idx === stageIndex;
                  return (
                    <button
                      key={st.id}
                      type="button"
                      onClick={() => {
                        setPlaying(false);
                        setStageIndex(idx);
                      }}
                      className={`w-full rounded-lg border px-3.5 py-3 text-left transition-colors ${
                        isActive
                          ? 'border-[#087E8B] bg-[#F2F5F7]'
                          : 'border-[#DCE3E8] bg-[#FFFFFF] hover:border-[#8495A5]'
                      }`}
                    >
                      <div className="flex items-baseline gap-2">
                        <span
                          className={`font-mono text-xs font-semibold tabular-nums ${
                            isActive ? 'text-[#087E8B]' : 'text-[#647586]'
                          }`}
                        >
                          {st.num}.
                        </span>
                        <span className="font-display text-sm font-semibold text-[#17232D]">
                          {st.title}
                        </span>
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-[#455563]">
                        {st.description}
                      </p>
                    </button>
                  );
                })}
              </div>
            </div>

            <p className="mt-4 border-t border-[#DCE3E8] pt-3 text-[11px] leading-relaxed text-[#647586]">
              {activeStage.num}. {activeStage.title} — Explanatory frontend animation illustrating
              drawing read, rotation/scale, mirror check, keystone correction, and feature snap.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
};
