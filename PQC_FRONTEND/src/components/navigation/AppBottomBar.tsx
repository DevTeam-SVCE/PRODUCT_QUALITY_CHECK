import React from 'react';
import { NavLink } from 'react-router-dom';
import { motion } from 'motion/react';
import {
  FileBarChart2,
  LayoutDashboard,
  ScanLine,
  Settings,
} from 'lucide-react';
import { useAppTranslation } from '../../i18n/LanguageContext';

/**
 * Persistent compact 4-icon bottom horizontal toolbar.
 * Order: Dashboard | Inspect Part (prioritised) | History & Reports | Settings
 * Icon-only visual presentation with full aria-label & title accessibility.
 */
export const AppBottomBar: React.FC = () => {
  const { t, effectiveReducedMotion } = useAppTranslation();

  const itemBase =
    'relative flex items-center justify-center rounded-lg h-11 px-4 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#087E8B]';

  return (
    <nav
      aria-label="Workspace Navigation"
      className="fixed bottom-0 inset-x-0 z-40 border-t border-[#DCE3E8] bg-[#FFFFFF]/95 backdrop-blur-sm px-4 py-2 shadow-[0_-4px_16px_rgba(23,35,45,0.06)]"
    >
      <div className="mx-auto grid max-w-md grid-cols-4 items-center gap-2">
        <NavLink
          to="/app"
          end
          aria-label={t.nav.dashboard}
          title={t.nav.dashboard}
          className={({ isActive }) =>
            `${itemBase} ${
              isActive
                ? 'bg-[#E9EFF2] text-[#087E8B]'
                : 'text-[#455563] hover:bg-[#F2F5F7] hover:text-[#17232D]'
            }`
          }
        >
          {({ isActive }) => (
            <>
              {isActive && (
                <motion.span
                  layoutId={effectiveReducedMotion ? undefined : 'bottom-bar-active'}
                  transition={{ type: 'spring', stiffness: 420, damping: 32 }}
                  className="pointer-events-none absolute inset-x-3 top-0 h-0.5 rounded-full bg-[#087E8B]"
                />
              )}
              <LayoutDashboard className="h-5 w-5 shrink-0" aria-hidden="true" />
            </>
          )}
        </NavLink>

        <NavLink
          to="/app/inspect"
          aria-label={t.nav.newInspection}
          title={t.nav.newInspection}
          className={({ isActive }) =>
            `${itemBase} border shadow-sm active:scale-[0.97] ${
              isActive
                ? 'border-[#066875] bg-[#066875] text-white ring-2 ring-[#087E8B]/25'
                : 'border-[#087E8B] bg-[#087E8B] text-white hover:bg-[#066875]'
            }`
          }
        >
          <ScanLine className="h-5 w-5 shrink-0" aria-hidden="true" />
        </NavLink>

        <NavLink
          to="/app/history"
          aria-label={t.nav.historyReports}
          title={t.nav.historyReports}
          className={({ isActive }) =>
            `${itemBase} ${
              isActive
                ? 'bg-[#E9EFF2] text-[#087E8B]'
                : 'text-[#455563] hover:bg-[#F2F5F7] hover:text-[#17232D]'
            }`
          }
        >
          {({ isActive }) => (
            <>
              {isActive && (
                <motion.span
                  layoutId={effectiveReducedMotion ? undefined : 'bottom-bar-active'}
                  transition={{ type: 'spring', stiffness: 420, damping: 32 }}
                  className="pointer-events-none absolute inset-x-3 top-0 h-0.5 rounded-full bg-[#087E8B]"
                />
              )}
              <FileBarChart2 className="h-5 w-5 shrink-0" aria-hidden="true" />
            </>
          )}
        </NavLink>

        <NavLink
          to="/app/settings"
          aria-label={t.nav.settings}
          title={t.nav.settings}
          className={({ isActive }) =>
            `${itemBase} ${
              isActive
                ? 'bg-[#E9EFF2] text-[#087E8B]'
                : 'text-[#455563] hover:bg-[#F2F5F7] hover:text-[#17232D]'
            }`
          }
        >
          {({ isActive }) => (
            <>
              {isActive && (
                <motion.span
                  layoutId={effectiveReducedMotion ? undefined : 'bottom-bar-active'}
                  transition={{ type: 'spring', stiffness: 420, damping: 32 }}
                  className="pointer-events-none absolute inset-x-3 top-0 h-0.5 rounded-full bg-[#087E8B]"
                />
              )}
              <Settings className="h-5 w-5 shrink-0" aria-hidden="true" />
            </>
          )}
        </NavLink>
      </div>
    </nav>
  );
};
