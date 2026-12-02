import React, { useState } from 'react';
import { CheckCircle2, RefreshCw } from 'lucide-react';
import { useAppTranslation } from '../../i18n/LanguageContext';
import { API_BASE_URL, describeApiError, getHealthLive, getHealthReady } from '../../api/pqcApi';
import type { LanguageCode } from '../../types/inspection';
import { LensCalibrationPanel } from '../../components/settings/LensCalibrationPanel';

export const SettingsPage: React.FC = () => {
  const { t, language, setLanguage, preferences, updatePreferences } =
    useAppTranslation();

  const [operatorName, setOperatorName] = useState(preferences.operatorName);
  const [stationLabel, setStationLabel] = useState(preferences.stationLabel);
  const [reducedMotionOverride, setReducedMotionOverride] = useState(
    preferences.reducedMotionOverride,
  );
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    updatePreferences({
      operatorName: operatorName.trim() || 'QC Operator',
      stationLabel: stationLabel.trim() || 'Bench Station A',
      units: 'mm',
      reducedMotionOverride,
    });
    setSavedNotice(t.settings.savedMessage);
    window.setTimeout(() => setSavedNotice(null), 2500);
  };

  const [health, setHealth] = useState<{ live: string; ready: string } | null>(null);
  const [checking, setChecking] = useState(false);

  // GET /health/live + GET /health/ready
  const handleCheckBackend = async () => {
    setChecking(true);
    const [live, ready] = await Promise.allSettled([getHealthLive(), getHealthReady()]);
    setHealth({
      live: live.status === 'fulfilled' ? live.value.status : describeApiError(live.reason),
      ready:
        ready.status === 'fulfilled'
          ? `${ready.value.status} (database ${ready.value.checks.database})`
          : describeApiError(ready.reason),
    });
    setChecking(false);
  };

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <section className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6">
        <h1 className="font-display text-2xl font-bold tracking-tight text-[#17232D]">
          {t.settings.title}
        </h1>
        <p className="mt-1 text-sm text-[#455563]">{t.settings.subtitle}</p>
      </section>

      {/* Language Selector */}
      <section className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6">
        <h2 className="font-display text-base font-semibold text-[#17232D]">
          {t.settings.languageSectionTitle}
        </h2>
        <p className="mt-1 text-xs text-[#647586]">
          {t.settings.languageSectionDesc}
        </p>

        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
          {(
            [
              { code: 'en', label: 'English' },
              { code: 'kn', label: 'ಕನ್ನಡ (Kannada)' },
              { code: 'hi', label: 'हिन्दी (Hindi)' },
            ] as Array<{ code: LanguageCode; label: string }>
          ).map((item) => {
            const active = language === item.code;
            return (
              <button
                key={item.code}
                type="button"
                aria-pressed={active}
                onClick={() => setLanguage(item.code)}
                className={`rounded-lg border px-4 py-3 text-left text-sm font-medium transition-colors ${
                  active
                    ? 'border-[#087E8B] bg-[#087E8B]/8 text-[#087E8B]'
                    : 'border-[#DCE3E8] bg-[#F2F5F7] text-[#17232D] hover:border-[#8495A5]'
                }`}
              >
                {item.label}
              </button>
            );
          })}
        </div>
      </section>

      {/* Operator & Display Preferences */}
      <form
        onSubmit={handleSave}
        className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6 space-y-4"
      >
        <h2 className="font-display text-base font-semibold text-[#17232D]">
          {t.settings.profileSectionTitle}
        </h2>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="operator-name-input"
              className="block text-xs font-medium text-[#17232D]"
            >
              {t.settings.operatorNameLabel}
            </label>
            <input
              id="operator-name-input"
              type="text"
              value={operatorName}
              onChange={(e) => setOperatorName(e.target.value)}
              className="mt-1.5 w-full rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2 text-sm text-[#17232D] focus:border-[#087E8B] focus:bg-[#FFFFFF] focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="station-label-input"
              className="block text-xs font-medium text-[#17232D]"
            >
              {t.settings.stationLabel}
            </label>
            <input
              id="station-label-input"
              type="text"
              value={stationLabel}
              onChange={(e) => setStationLabel(e.target.value)}
              className="mt-1.5 w-full rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3 py-2 text-sm text-[#17232D] focus:border-[#087E8B] focus:bg-[#FFFFFF] focus:outline-none"
            />
          </div>
        </div>

        <div className="flex items-center justify-between gap-4 border-t border-[#DCE3E8] pt-4">
          <span className="text-xs font-medium text-[#17232D]">
            {t.settings.unitsLabel}
          </span>
          <span className="font-mono text-xs text-[#647586]">
            Millimeters (mm)
          </span>
        </div>

        <label className="flex items-center gap-3 pt-1 cursor-pointer">
          <input
            type="checkbox"
            checked={reducedMotionOverride}
            onChange={(e) => setReducedMotionOverride(e.target.checked)}
            className="h-4 w-4 accent-[#087E8B]"
          />
          <span className="text-sm text-[#455563]">
            {t.settings.reducedMotionLabel}
          </span>
        </label>

        <div className="flex flex-wrap items-center gap-4 pt-2">
          <button
            type="submit"
            className="rounded-md bg-[#087E8B] px-5 py-2 text-sm font-semibold text-white hover:bg-[#066875] transition-colors"
          >
            {t.settings.saveBtn}
          </button>

          {savedNotice && (
            <span
              role="status"
              className="inline-flex items-center gap-1.5 text-xs font-medium text-[#16A36A]"
            >
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              <span>{savedNotice}</span>
            </span>
          )}
        </div>
      </form>

      {/* Backend connection */}
      <section className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6">
        <h2 className="font-display text-base font-semibold text-[#17232D]">Backend connection</h2>
        <p className="mt-1 text-xs text-[#647586]">
          API base URL: <span className="font-mono text-[#17232D]">{API_BASE_URL}</span> (VITE_INSPECTION_API_BASE_URL)
        </p>
        {health && (
          <dl className="mt-3 space-y-1 text-xs text-[#455563]">
            <div>
              /health/live: <span className="font-mono text-[#17232D]">{health.live}</span>
            </div>
            <div>
              /health/ready: <span className="font-mono text-[#17232D]">{health.ready}</span>
            </div>
          </dl>
        )}
        <button
          type="button"
          onClick={handleCheckBackend}
          disabled={checking}
          className="mt-4 inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#F2F5F7] px-3.5 py-2 text-xs font-medium text-[#17232D] hover:border-[#087E8B] disabled:opacity-60"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${checking ? 'animate-spin' : ''}`} aria-hidden="true" />
          <span>Check backend</span>
        </button>
      </section>

      <LensCalibrationPanel />
    </div>
  );
};
