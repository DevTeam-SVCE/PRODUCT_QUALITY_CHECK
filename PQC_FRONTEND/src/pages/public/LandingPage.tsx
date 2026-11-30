import React from 'react';
import { Link } from 'react-router-dom';
import { motion } from 'motion/react';
import { ArrowRight } from 'lucide-react';
import { PublicHeader } from '../../components/navigation/PublicHeader';
import { FlangeViewport3D } from '../../components/3d/FlangeViewport3D';
import { useAppTranslation } from '../../i18n/LanguageContext';

/** Subtle architectural CAD corner ticks inside 3D viewports */
const CadReticleOverlay: React.FC = () => (
  <div className="pointer-events-none absolute inset-3" aria-hidden="true">
    <span className="absolute left-0 top-0 h-3.5 w-3.5 border-l border-t border-[#35D0BE]/55" />
    <span className="absolute right-0 top-0 h-3.5 w-3.5 border-r border-t border-[#35D0BE]/55" />
    <span className="absolute bottom-0 left-0 h-3.5 w-3.5 border-b border-l border-[#35D0BE]/55" />
    <span className="absolute bottom-0 right-0 h-3.5 w-3.5 border-b border-r border-[#35D0BE]/55" />
  </div>
);

export const LandingPage: React.FC = () => {
  const { t, effectiveReducedMotion, language, setLanguage } = useAppTranslation();

  const heroEnter = (delay: number) =>
    effectiveReducedMotion
      ? {}
      : {
          initial: { opacity: 0, y: 12 },
          animate: { opacity: 1, y: 0 },
          transition: { duration: 0.36, delay, ease: [0.22, 1, 0.36, 1] as const },
        };

  return (
    <div className="flex min-h-screen flex-col bg-[#F2F5F7] text-[#455563]">
      <PublicHeader />

      <main className="flex flex-1 flex-col justify-center bg-[#FFFFFF]">
        {/* HERO SECTION ONLY */}
        <section id="home" className="bg-[#FFFFFF]">
          <div className="mx-auto grid max-w-7xl grid-cols-1 items-stretch gap-10 px-4 py-12 sm:px-6 lg:grid-cols-12 lg:py-16 lg:px-8">
            <div className="flex flex-col justify-center lg:col-span-5">
              <motion.p
                {...heroEnter(0)}
                className="font-mono text-[11px] font-semibold tracking-wider text-[#087E8B]"
              >
                INDUSTRIAL PART QUALITY INSPECTION
              </motion.p>
              <motion.h1
                {...heroEnter(0.06)}
                className="mt-3 font-display text-3xl sm:text-4xl lg:text-[2.75rem] font-bold tracking-tight text-[#17232D] text-balance leading-[1.1]"
              >
                {t.publicSite.heroHeading}
              </motion.h1>
              <motion.p
                {...heroEnter(0.12)}
                className="mt-5 max-w-xl text-base leading-relaxed text-[#455563]"
              >
                {t.publicSite.heroSupport}
              </motion.p>

              <motion.div
                {...heroEnter(0.18)}
                className="mt-8 flex items-center gap-4"
              >
                <Link
                  to="/app/inspect"
                  className="group inline-flex items-center gap-2 rounded-md bg-[#087E8B] px-6 py-3 text-sm font-semibold text-white hover:bg-[#066875] transition-all active:scale-[0.99] whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#087E8B] focus-visible:ring-offset-2 shadow-sm"
                >
                  <span>{t.publicSite.startInspection}</span>
                  <ArrowRight
                    className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-0.5"
                    aria-hidden="true"
                  />
                </Link>
              </motion.div>

              <motion.div
                {...heroEnter(0.24)}
                className="mt-8 flex flex-wrap items-center gap-x-2.5 gap-y-1 border-t border-[#DCE3E8] pt-4 text-xs text-[#647586]"
              >
                <span>STEP (.step / .stp) model reference</span>
                <span aria-hidden="true">·</span>
                <span>Camera capture or image upload</span>
                <span aria-hidden="true">·</span>
                <span>Tolerance &amp; guard-band verification</span>
              </motion.div>
            </div>

            <motion.div
              {...heroEnter(0.1)}
              className="lg:col-span-7 flex flex-col"
            >
              <div className="relative flex-1 min-h-[380px] sm:min-h-[450px] lg:min-h-[480px] rounded-xl border border-[#DCE3E8] bg-[#17232D] bg-cad-grid overflow-hidden shadow-[0_14px_34px_rgba(23,35,45,0.1)]">
                <div
                  className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_50%_46%,rgba(53,208,190,0.14),transparent_66%)]"
                  aria-hidden="true"
                />
                <div
                  className="cad-sweep-line pointer-events-none absolute inset-x-0 top-0 z-10 h-0.5 bg-gradient-to-r from-transparent via-[#35D0BE]/70 to-transparent"
                  aria-hidden="true"
                />
                <FlangeViewport3D
                  mode="hero"
                  reducedMotion={effectiveReducedMotion}
                  ariaLabel={t.publicSite.heroViewportCaption}
                />
                <CadReticleOverlay />

                {/* CAD Corner Telemetry Readouts */}
                <div className="pointer-events-none absolute left-4 top-4 z-10 rounded-md border border-white/10 bg-[#0F1821]/82 px-3 py-2 text-[10px] font-mono">
                  <p className="font-semibold tracking-wider text-[#35D0BE]">
                    PRECISION FLANGE · 19-HOLE GEOMETRY
                  </p>
                  <p className="mt-0.5 text-[#B8C2CC]">Machined aluminum · Rim notch profile</p>
                </div>

                <div className="pointer-events-none absolute right-4 top-4 z-10 hidden sm:block rounded-md border border-white/10 bg-[#0F1821]/82 px-3 py-2 text-right text-[10px] font-mono">
                  <p className="font-semibold tracking-wider text-[#35D0BE]">
                    CENTRAL BORE · 1 THROUGH-BORE
                  </p>
                  <p className="mt-0.5 text-[#B8C2CC]">Circular bore · Raised hub ring</p>
                </div>

                <div className="pointer-events-none absolute bottom-4 left-4 z-10 rounded-md border border-white/10 bg-[#0F1821]/82 px-3 py-2 text-[10px] font-mono">
                  <p className="font-semibold tracking-wider text-[#DCE3E8]">
                    PERIPHERAL HOLES · 19 EXTRUDED
                  </p>
                  <p className="mt-0.5 text-[#8495A5]">3 sectors · 16 medium + 3 small</p>
                </div>

                <div className="pointer-events-none absolute bottom-4 right-4 z-10 text-right">
                  <span className="inline-block rounded border border-white/15 bg-[#0F1821]/82 px-2.5 py-1 text-[10px] font-mono text-[#DCE3E8]">
                    Drag to orbit · Move pointer to tilt
                  </span>
                </div>
              </div>
              <p className="mt-2 text-right text-[11px] text-[#647586]">
                {t.publicSite.modelFootnote}
              </p>
            </motion.div>
          </div>
        </section>
      </main>

      <footer className="border-t border-[#DCE3E8] bg-[#FFFFFF] py-6">
        <div className="mx-auto flex max-w-7xl flex-col gap-4 px-4 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
          <p className="text-xs text-[#647586]">{t.publicSite.footerNote}</p>
          <div className="flex items-center gap-2 text-xs text-[#647586]">
            <span>{t.settings.languageLabel}:</span>
            <button
              type="button"
              onClick={() => setLanguage('en')}
              className={`px-2 py-0.5 rounded transition-colors ${
                language === 'en'
                  ? 'bg-[#F2F5F7] text-[#087E8B] font-semibold border border-[#DCE3E8]'
                  : 'hover:text-[#17232D]'
              }`}
            >
              English
            </button>
            <button
              type="button"
              onClick={() => setLanguage('kn')}
              className={`px-2 py-0.5 rounded transition-colors ${
                language === 'kn'
                  ? 'bg-[#F2F5F7] text-[#087E8B] font-semibold border border-[#DCE3E8]'
                  : 'hover:text-[#17232D]'
              }`}
            >
              ಕನ್ನಡ
            </button>
            <button
              type="button"
              onClick={() => setLanguage('hi')}
              className={`px-2 py-0.5 rounded transition-colors ${
                language === 'hi'
                  ? 'bg-[#F2F5F7] text-[#087E8B] font-semibold border border-[#DCE3E8]'
                  : 'hover:text-[#17232D]'
              }`}
            >
              हिन्दी
            </button>
          </div>
        </div>
      </footer>
    </div>
  );
};
