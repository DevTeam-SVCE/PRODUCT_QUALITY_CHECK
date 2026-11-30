import React, { Suspense, lazy } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, CheckCircle2, Layers, Minimize2 } from 'lucide-react';
import { useAppTranslation } from '../../i18n/LanguageContext';

const FlangeViewport3D = lazy(() =>
  import('../3d/FlangeViewport3D').then((m) => ({
    default: m.FlangeViewport3D,
  })),
);

interface ExplodedExplorerSectionProps {
  sectionRef: React.RefObject<HTMLElement | null>;
  explodeProgress: number;
  onSliderChange: (val: number) => void;
  onToggleExplode: () => void;
  reducedMotion: boolean;
}

interface CalloutCardItem {
  tag: string;
  verified: boolean;
  title: string;
  detail: string;
  threshold: number;
}

const LEFT_CALLOUTS: CalloutCardItem[] = [
  {
    tag: 'ILLUSTRATIVE ASSEMBLY LAYER',
    verified: false,
    title: '3 Alignment Dowel Pins',
    detail: 'Illustrative pins aligned to the 3 internal pocket ports',
    threshold: 0.45,
  },
  {
    tag: 'VERIFIED FROM REFERENCE',
    verified: true,
    title: 'Raised Annular Hub & Central Bore',
    detail: 'Central circular through-bore + chamfered lip',
    threshold: 0.12,
  },
  {
    tag: 'VERIFIED FROM REFERENCE',
    verified: true,
    title: 'Stepped Channel & 3 Internal Pocket Ports',
    detail: 'Recessed annular channel · 3 internal pocket holes',
    threshold: 0.22,
  },
];

const RIGHT_CALLOUTS: CalloutCardItem[] = [
  {
    tag: 'ILLUSTRATIVE ASSEMBLY LAYER',
    verified: false,
    title: 'Internal Spacer Collar',
    detail: 'Illustrative axial collar seated in recessed channel',
    threshold: 0.38,
  },
  {
    tag: 'ILLUSTRATIVE ASSEMBLY LAYER',
    verified: false,
    title: 'Elastomeric Sealing Shim',
    detail: 'Illustrative internal assembly gasket ring',
    threshold: 0.55,
  },
  {
    tag: 'VERIFIED FROM REFERENCE',
    verified: true,
    title: '19-Hole Outer Rim & Wide Indexing Notch',
    detail: '16 medium + 3 small through-holes · 1 wide notch',
    threshold: 0.08,
  },
];

const CalloutCard: React.FC<{ item: CalloutCardItem; progress: number }> = ({
  item,
  progress,
}) => {
  const active = progress >= item.threshold;
  return (
    <div
      className={`rounded-lg border px-3.5 py-2.5 transition-all duration-300 ${
        active
          ? item.verified
            ? 'border-[#35D0BE]/50 bg-[#0F1B24]/92 shadow-[0_6px_18px_rgba(0,0,0,0.28)]'
            : 'border-[#E5A12A]/45 bg-[#0F1B24]/92 shadow-[0_6px_18px_rgba(0,0,0,0.28)]'
          : 'border-white/12 bg-[#0F1B24]/78 opacity-85'
      }`}
    >
      <p
        className={`font-mono text-[10px] font-semibold tracking-wider ${
          item.verified ? 'text-[#35D0BE]' : 'text-[#E5A12A]'
        }`}
      >
        {item.tag}
      </p>
      <h3 className="mt-0.5 font-display text-xs sm:text-[13px] font-semibold text-white">
        {item.title}
      </h3>
      <p className="mt-0.5 text-[11px] leading-snug text-[#B8C2CC]">{item.detail}</p>
    </div>
  );
};

export const ExplodedExplorerSection: React.FC<ExplodedExplorerSectionProps> = ({
  sectionRef,
  explodeProgress,
  onSliderChange,
  onToggleExplode,
  reducedMotion,
}) => {
  const { t } = useAppTranslation();
  const isExploded = explodeProgress >= 0.5;
  const pct = Math.round(explodeProgress * 100);

  return (
    <section
      id="hardware-explorer"
      ref={sectionRef}
      className="border-y border-[#DCE3E8] bg-[#FFFFFF] py-14 sm:py-16"
    >
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="max-w-3xl" data-gsap-fade>
          <h2 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-[#17232D] text-balance">
            3D Hardware Architecture Explorer
          </h2>
          <p className="mt-2 text-sm sm:text-base leading-relaxed text-[#455563]">
            Scroll through the precision flange assembly to inspect how outer rims, central bores,
            pocket ports, and indexing notches separate for multi-feature verification.
          </p>
        </div>

        {/* Explorer Viewport Shell */}
        <div
          data-gsap-fade
          className="mt-8 overflow-hidden rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] shadow-[0_8px_24px_rgba(23,35,45,0.06)]"
        >
          {/* Top Technical Telemetry Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#253543] bg-[#0F1821] px-4 py-2.5 text-[11px] font-mono text-[#B8C2CC]">
            <span className="font-semibold tracking-wider text-[#DCE3E8]">
              CIRCULAR MACHINED FLANGE · 19 PERIPHERAL HOLES · 1 CENTRAL BORE
            </span>
            <span className="tracking-wider text-[#8495A5]">
              22 EXTRACTED FEATURES · SCROLL OR DRAG SLIDER TO EXPLODE
            </span>
          </div>

          {/* Dark 3D Exploded Canvas + Flanking Callout Cards */}
          <div className="relative bg-[#17232D] bg-cad-grid">
            <div
              className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_50%_48%,rgba(53,208,190,0.12),transparent_65%)]"
              aria-hidden="true"
            />

            {/* Top Inner Telemetry Strip */}
            <div className="pointer-events-none relative z-10 flex items-center justify-between px-4 pt-3 text-[11px] font-mono tracking-wider text-[#35D0BE]">
              <span>
                3D EXPLODED ASSEMBLY · VERIFIED GEOMETRY VS ILLUSTRATIVE LAYERS · AXIAL OFFSET{' '}
                <span className="tabular-nums">{pct}%</span>
              </span>
            </div>

            <div className="relative h-[380px] sm:h-[460px] lg:h-[520px] w-full">
              <Suspense
                fallback={
                  <div className="flex h-full w-full items-center justify-center text-xs text-[#8495A5]">
                    Loading 3D assembly...
                  </div>
                }
              >
                <FlangeViewport3D
                  mode="exploded"
                  explodeProgress={explodeProgress}
                  reducedMotion={reducedMotion}
                  ariaLabel={t.publicSite.explodedHeading}
                />
              </Suspense>

              {/* Desktop Left Flanking Callouts */}
              <div className="pointer-events-none absolute inset-y-8 left-4 z-10 hidden w-64 flex-col justify-between lg:flex">
                {LEFT_CALLOUTS.map((item) => (
                  <CalloutCard key={item.title} item={item} progress={explodeProgress} />
                ))}
              </div>

              {/* Desktop Right Flanking Callouts */}
              <div className="pointer-events-none absolute inset-y-8 right-4 z-10 hidden w-64 flex-col justify-between lg:flex">
                {RIGHT_CALLOUTS.map((item) => (
                  <CalloutCard key={item.title} item={item} progress={explodeProgress} />
                ))}
              </div>
            </div>

            {/* Responsive Callouts Below Viewport on Mobile / Tablet */}
            <div className="grid grid-cols-1 gap-2.5 border-t border-white/10 p-4 sm:grid-cols-2 lg:hidden">
              {[...LEFT_CALLOUTS, ...RIGHT_CALLOUTS].map((item) => (
                <CalloutCard key={item.title} item={item} progress={explodeProgress} />
              ))}
            </div>
          </div>

          {/* Slider + Toggle Control Bar */}
          <div className="flex flex-col gap-3 border-t border-[#DCE3E8] bg-[#FFFFFF] px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between sm:px-5">
            <div className="flex flex-1 items-center gap-3">
              <label
                htmlFor="exploded-slider"
                className="text-xs font-medium text-[#455563] whitespace-nowrap"
              >
                {t.publicSite.explodedSliderLabel}
              </label>
              <input
                id="exploded-slider"
                type="range"
                min={0}
                max={1}
                step={0.01}
                value={explodeProgress}
                onChange={(e) => onSliderChange(Number(e.target.value))}
                className="w-full max-w-xs accent-[#087E8B]"
              />
              <span className="font-mono text-xs font-semibold text-[#087E8B] tabular-nums w-10">
                {pct}%
              </span>
            </div>

            <button
              type="button"
              onClick={onToggleExplode}
              className="inline-flex items-center justify-center gap-2 rounded-md bg-[#087E8B] px-4 py-2 text-xs font-semibold text-white hover:bg-[#066875] transition-colors whitespace-nowrap shrink-0"
            >
              {isExploded ? (
                <>
                  <Minimize2 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Re-form Assembly</span>
                </>
              ) : (
                <>
                  <Layers className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Explode Layers</span>
                </>
              )}
            </button>
          </div>
        </div>

        {/* Bottom Specification Summary Card */}
        <div
          data-gsap-fade
          className="mt-5 grid grid-cols-1 gap-6 rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6 lg:grid-cols-12 lg:items-center"
        >
          <div className="lg:col-span-5">
            <p className="font-mono text-[11px] font-semibold tracking-wider text-[#087E8B]">
              PRIMARY SHOWCASE HARDWARE SPECIFICATION
            </p>
            <h3 className="mt-1.5 font-display text-lg font-bold text-[#17232D]">
              Circular Machined Flange with 19 Peripheral Holes &amp; Rim Notch
            </h3>
            <p className="mt-2 text-xs sm:text-sm leading-relaxed text-[#455563]">
              Derived from repository circular flange geometry: central through-bore, concentric
              stepped recessed channel with 3 internal pocket ports, and 19 peripheral rim holes.
            </p>
          </div>

          <div className="lg:col-span-4 border-t border-[#DCE3E8] pt-4 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-6">
            <p className="font-mono text-[11px] font-semibold tracking-wider text-[#647586]">
              VERIFIED GEOMETRY FEATURES
            </p>
            <ul className="mt-2.5 space-y-1.5 text-xs text-[#455563]">
              {[
                '1 central circular through-bore',
                '19 peripheral holes across 3 sectors',
                '3 internal scallop pocket ports',
                '1 wide outer-rim indexing notch',
              ].map((feat) => (
                <li key={feat} className="flex items-center gap-2">
                  <CheckCircle2
                    className="h-3.5 w-3.5 shrink-0 text-[#087E8B]"
                    aria-hidden="true"
                  />
                  <span>{feat}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="lg:col-span-3 flex flex-col gap-4 border-t border-[#DCE3E8] pt-4 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-6">
            <div className="grid grid-cols-2 gap-3">
              <div className="rounded-lg border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2.5">
                <p className="font-mono text-[10px] tracking-wider text-[#647586]">
                  PERIPHERAL HOLES
                </p>
                <p className="mt-0.5 font-display text-xl font-bold text-[#17232D] tabular-nums">
                  19
                </p>
              </div>
              <div className="rounded-lg border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2.5">
                <p className="font-mono text-[10px] tracking-wider text-[#647586]">
                  CENTRAL BORE
                </p>
                <p className="mt-0.5 font-display text-xl font-bold text-[#17232D] tabular-nums">
                  1
                </p>
              </div>
            </div>

            <Link
              to="/app"
              className="group inline-flex items-center justify-center gap-2 rounded-md bg-[#087E8B] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#066875] transition-colors whitespace-nowrap"
            >
              <span>{t.publicSite.openWorkspace}</span>
              <ArrowRight
                className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5"
                aria-hidden="true"
              />
            </Link>
          </div>
        </div>
      </div>
    </section>
  );
};
