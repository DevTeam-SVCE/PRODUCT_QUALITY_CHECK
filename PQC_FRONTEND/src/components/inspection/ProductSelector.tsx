import React from 'react';
import type { LibraryDrawing } from '../../api/pqcApi';

/** One choice of the selector: a parts-library drawing (a product face), labelled for an operator. */
export interface ProductOption {
  value: string;
  label: string;
}

const VIEW_LABEL: Record<string, string> = {
  pz: '+Z face', mz: '-Z face', py: '+Y face', my: '-Y face', px: '+X face', mx: '-X face',
};

/** Library drawings as selector options, grouped by product (part) name, built-in products first. */
export function productOptions(drawings: readonly LibraryDrawing[]): ProductOption[] {
  return [...drawings]
    .sort((a, b) => (a.source === b.source ? 0 : a.source === 'builtin' ? -1 : 1) || a.part.localeCompare(b.part)
      || a.file.localeCompare(b.file))
    .map((d) => ({
      value: d.file,
      label: d.view ? `${d.part} — ${VIEW_LABEL[d.view] ?? d.view}` : d.file.replace(/\.(dxf|json)$/i, ''),
    }));
}

export interface ProductSelectorProps {
  /** Selected library drawing file, or null = identify the product automatically. */
  value: string | null;
  onChange: (drawing: string | null) => void;
  drawings: readonly LibraryDrawing[] | null;
  loadError: string | null;
  /** Set while a drawing file or a new STEP model is chosen (they decide the drawing instead). */
  disabledReason?: string | null;
}

/**
 * Which product is being inspected: identified automatically from the photo (recommended), or chosen from the
 * parts library (sent as options.library_drawing; the backend then skips identification and uses that drawing).
 */
export const ProductSelector: React.FC<ProductSelectorProps> = ({ value, onChange, drawings, loadError, disabledReason }) => {
  const options = productOptions(drawings ?? []);
  return (
    <section
      aria-labelledby="product-selector-heading"
      data-testid="product-selector"
      className="rounded-xl border border-[#DCE3E8] bg-[#FFFFFF] p-6 sm:p-8"
    >
      <h2 id="product-selector-heading" className="font-display text-xl font-bold text-[#17232D]">
        Product
      </h2>
      <p className="mt-1 text-xs text-[#647586]">
        The backend identifies the product from the photo and selects its drawing. Choose a product only to inspect
        the photo against that drawing (for example when the identification was ambiguous).
      </p>
      {disabledReason ? (
        <p className="mt-4 rounded-lg bg-[#F2F5F7] px-4 py-3 text-xs text-[#647586]" data-testid="product-selector-disabled">
          {disabledReason}
        </p>
      ) : (
        <label className="mt-4 block text-xs font-medium text-[#455563]">
          Product / face
          <select
            data-testid="product-select"
            value={value ?? ''}
            onChange={(e) => onChange(e.target.value || null)}
            className="mt-1 block w-full rounded-md border border-[#DCE3E8] bg-[#FFFFFF] px-3 py-2 text-sm text-[#17232D]"
          >
            <option value="">Identify automatically from the photo (recommended)</option>
            {options.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
      )}
      {loadError && (
        <p role="alert" className="mt-2 text-xs text-[#DC5454]">
          The parts library could not be listed ({loadError}); automatic identification still works.
        </p>
      )}
    </section>
  );
};
