import React, { createContext, useContext, useEffect, useState } from 'react';
import type { LanguageCode, OperatorPreferences } from '../types/inspection';
import { TRANSLATIONS, type TranslationDictionary } from './translations';

interface AppContextValue {
  language: LanguageCode;
  setLanguage: (lang: LanguageCode) => void;
  t: TranslationDictionary;
  preferences: OperatorPreferences;
  updatePreferences: (next: OperatorPreferences) => void;
  effectiveReducedMotion: boolean;
}

const LANG_STORAGE_KEY = 'pqc_language';
const PREF_STORAGE_KEY = 'pqc_preferences';

const DEFAULT_PREFERENCES: OperatorPreferences = {
  operatorName: 'QC Operator',
  stationLabel: 'Bench Station A',
  units: 'mm',
  reducedMotionOverride: false,
};

const LanguageContext = createContext<AppContextValue | null>(null);

export const LanguageProvider: React.FC<{ children: React.ReactNode }> = ({
  children,
}) => {
  const [language, setLanguageState] = useState<LanguageCode>(() => {
    try {
      const saved = window.localStorage.getItem(LANG_STORAGE_KEY);
      if (saved === 'en' || saved === 'kn' || saved === 'hi') {
        return saved;
      }
    } catch {
      // Ignore storage errors
    }
    return 'en';
  });

  const [preferences, setPreferences] = useState<OperatorPreferences>(() => {
    try {
      const raw = window.localStorage.getItem(PREF_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as Partial<OperatorPreferences>;
        return { ...DEFAULT_PREFERENCES, ...parsed, units: 'mm' };
      }
    } catch {
      // Ignore parse/storage errors
    }
    return DEFAULT_PREFERENCES;
  });

  const [systemReducedMotion, setSystemReducedMotion] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    setSystemReducedMotion(mq.matches);
    const onChange = (e: MediaQueryListEvent) => setSystemReducedMotion(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  const setLanguage = (lang: LanguageCode) => {
    setLanguageState(lang);
    try {
      window.localStorage.setItem(LANG_STORAGE_KEY, lang);
    } catch {
      // Ignore storage errors
    }
    document.documentElement.lang = lang;
  };

  const updatePreferences = (next: OperatorPreferences) => {
    setPreferences(next);
    try {
      window.localStorage.setItem(PREF_STORAGE_KEY, JSON.stringify(next));
    } catch {
      // Ignore storage errors
    }
  };

  return (
    <LanguageContext.Provider
      value={{
        language,
        setLanguage,
        t: TRANSLATIONS[language],
        preferences,
        updatePreferences,
        effectiveReducedMotion:
          systemReducedMotion || preferences.reducedMotionOverride,
      }}
    >
      {children}
    </LanguageContext.Provider>
  );
};

export function useAppTranslation(): AppContextValue {
  const ctx = useContext(LanguageContext);
  if (!ctx) {
    throw new Error('useAppTranslation must be used within LanguageProvider');
  }
  return ctx;
}
