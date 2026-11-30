import React, { useEffect, useId, useRef, useState } from 'react';
import { motion } from 'motion/react';
import { ChevronDown } from 'lucide-react';
import { useAppTranslation } from '../../i18n/LanguageContext';

interface ExpandableParagraphProps {
  text: string;
  className?: string;
}

/**
 * Reusable ExpandableParagraph for public marketing/technical explanations.
 * - Shows ~3 lines initially with a downward chevron.
 * - Expands automatically on mouse pointer enter and collapses on pointer leave.
 * - Supports tap/click and keyboard Enter/Space with aria-expanded.
 * - Measures actual scrollHeight and animates height + opacity smoothly
 *   to prevent sudden layout jumps.
 */
export const ExpandableParagraph: React.FC<ExpandableParagraphProps> = ({
  text,
  className = '',
}) => {
  const { t, effectiveReducedMotion } = useAppTranslation();
  const [hovered, setHovered] = useState(false);
  const [pinned, setPinned] = useState(false);
  const contentRef = useRef<HTMLParagraphElement | null>(null);
  const [fullHeight, setFullHeight] = useState<number | null>(null);
  const collapsedHeight = 68; // ~3 lines at text-sm leading-relaxed
  const contentId = useId();

  const expanded = hovered || pinned;

  useEffect(() => {
    const measure = () => {
      if (contentRef.current) {
        setFullHeight(contentRef.current.scrollHeight);
      }
    };
    measure();
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, [text]);

  const targetHeight = expanded
    ? Math.max(fullHeight ?? collapsedHeight, collapsedHeight)
    : collapsedHeight;

  const handleToggleClick = () => {
    if (pinned) {
      setPinned(false);
      setHovered(false);
    } else {
      setPinned(true);
    }
  };

  return (
    <div
      className={`group relative ${className}`}
      onPointerEnter={(e) => {
        if (e.pointerType === 'mouse') {
          setHovered(true);
        }
      }}
      onPointerLeave={(e) => {
        if (e.pointerType === 'mouse') {
          setHovered(false);
          setPinned(false);
        }
      }}
    >
      <button
        type="button"
        aria-expanded={expanded}
        aria-controls={contentId}
        onClick={handleToggleClick}
        className="w-full text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-[#087E8B] rounded-md"
      >
        <motion.div
          id={contentId}
          initial={false}
          animate={{
            height: targetHeight,
            opacity: expanded ? 1 : 0.92,
          }}
          transition={
            effectiveReducedMotion
              ? { duration: 0 }
              : { duration: 0.28, ease: [0.22, 1, 0.36, 1] }
          }
          className="relative overflow-hidden"
        >
          <p
            ref={contentRef}
            className="text-sm leading-relaxed text-[#455563]"
          >
            {text}
          </p>
        </motion.div>

        <span className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-[#087E8B] transition-colors group-hover:text-[#066875]">
          <motion.span
            animate={{ rotate: expanded ? 180 : 0 }}
            transition={
              effectiveReducedMotion
                ? { duration: 0 }
                : { duration: 0.22, ease: [0.22, 1, 0.36, 1] }
            }
            className="inline-flex"
          >
            <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
          </motion.span>
          <span>{expanded ? t.publicSite.lessLabel : t.publicSite.moreLabel}</span>
        </span>
      </button>
    </div>
  );
};
