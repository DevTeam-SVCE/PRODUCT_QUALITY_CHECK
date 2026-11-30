import React from 'react';
import { Link } from 'react-router-dom';
import { useAppTranslation } from '../../i18n/LanguageContext';

export const PublicHeader: React.FC = () => {
  const { t } = useAppTranslation();

  return (
    <header className="sticky top-0 z-30 border-b border-[#DCE3E8] bg-[#FFFFFF]/95 backdrop-blur-sm">
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-8 px-4 sm:px-6 lg:px-8 h-16">
        <Link
          to="/"
          className="font-display text-sm sm:text-base font-bold tracking-tight text-[#17232D] whitespace-nowrap shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#087E8B] rounded"
        >
          {t.brandName}
        </Link>
      </div>
    </header>
  );
};
