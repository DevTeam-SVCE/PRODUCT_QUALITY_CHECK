import React, { useEffect, useState } from 'react';
import { Link, Outlet, useNavigate } from 'react-router-dom';
import { Globe, Home, LogOut } from 'lucide-react';
import { logout } from '../../api/pqcApi';
import { getSession, onSessionChange, type StoredSession } from '../../api/session';
import { AppBottomBar } from '../navigation/AppBottomBar';
import { useAppTranslation } from '../../i18n/LanguageContext';

export const AppShell: React.FC = () => {
  const { t, language, setLanguage } = useAppTranslation();
  const navigate = useNavigate();
  const [session, setSessionState] = useState<StoredSession | null>(() => getSession());
  useEffect(() => onSessionChange(setSessionState), []);

  return (
    <div className="min-h-screen bg-[#F2F5F7] text-[#455563] flex flex-col">
      <header className="sticky top-0 z-30 border-b border-[#DCE3E8] bg-[#FFFFFF]/95 backdrop-blur-sm">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <div className="flex items-center min-w-0">
            <Link
              to="/app"
              className="font-display text-sm font-bold tracking-tight text-[#17232D] whitespace-nowrap shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#087E8B] rounded"
            >
              {t.brandName}
            </Link>
          </div>

          <div className="flex items-center gap-3 shrink-0">
            <label htmlFor="header-lang-select" className="sr-only">
              {t.settings.languageLabel}
            </label>
            <div className="inline-flex items-center gap-1.5 rounded border border-[#DCE3E8] bg-[#F2F5F7] px-2 py-1">
              <Globe className="h-3.5 w-3.5 text-[#647586]" aria-hidden="true" />
              <select
                id="header-lang-select"
                value={language}
                onChange={(e) =>
                  setLanguage(e.target.value as 'en' | 'kn' | 'hi')
                }
                className="bg-transparent text-xs font-medium text-[#17232D] focus:outline-none"
              >
                <option value="en">EN</option>
                <option value="kn">ಕನ್ನಡ</option>
                <option value="hi">हिन्दी</option>
              </select>
            </div>

            {session && (
              <div className="inline-flex items-center gap-2" data-testid="session-user">
                <span className="hidden sm:inline text-xs text-[#455563] max-w-[160px] truncate">
                  {session.user.display_name || session.user.email}
                </span>
                <button
                  type="button"
                  onClick={async () => {
                    await logout();
                    navigate('/login');
                  }}
                  className="inline-flex items-center gap-1 rounded border border-[#DCE3E8] bg-[#FFFFFF] px-2.5 py-1 text-xs font-medium text-[#17232D] hover:border-[#DC5454] hover:text-[#DC5454]"
                >
                  <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Sign out</span>
                </button>
              </div>
            )}

            <Link
              to="/"
              aria-label={t.nav.homePage}
              className="inline-flex items-center gap-1.5 rounded border border-[#DCE3E8] bg-[#FFFFFF] px-3 py-1 text-xs font-medium text-[#17232D] hover:border-[#087E8B] hover:text-[#087E8B] transition-colors whitespace-nowrap"
            >
              <Home className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{t.nav.homePage}</span>
            </Link>
          </div>
        </div>
      </header>

      <main className="flex-1 pb-24">
        <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
          <Outlet />
        </div>
      </main>

      <AppBottomBar />
    </div>
  );
};
