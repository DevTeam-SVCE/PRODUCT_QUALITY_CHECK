import React, { useRef, useState } from 'react';
import { AlertCircle, Box, CheckCircle2, Loader2, Upload } from 'lucide-react';
import { addLibraryPart, describeApiError, type AddPartResponse } from '../../api/pqcApi';

/**
 * Shown when a photo was submitted without a drawing and the part was not found in the parts library:
 * the operator adds the part once from its STEP model, then re-runs the same photo, which is then matched.
 */
export const NewPartFromStepPanel: React.FC<{ onAddedRerun: () => void }> = ({ onAddedRerun }) => {
  const inputRef = useRef<HTMLInputElement>(null);
  const [step, setStep] = useState<File | null>(null);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [added, setAdded] = useState<AddPartResponse | null>(null);

  const pick = (file: File | undefined) => {
    setError(null);
    if (!file) return;
    if (!/\.(step|stp)$/i.test(file.name)) {
      setError('Choose the module’s STEP file (.step or .stp).');
      return;
    }
    setStep(file);
    if (!name) setName(file.name.replace(/\.(step|stp)$/i, '').replace(/[^A-Za-z0-9_.-]+/g, '-').slice(0, 64));
  };

  const submit = async () => {
    if (!step || !name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      setAdded(await addLibraryPart(step, name.trim()));
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section
      data-testid="new-part-panel"
      aria-labelledby="new-part-heading"
      className="rounded-xl border border-[#E0A53A]/50 bg-[#FFF8EC] p-6 sm:p-8"
    >
      <div className="flex items-start gap-3">
        <Box className="mt-0.5 h-5 w-5 shrink-0 text-[#B7791F]" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <h2 id="new-part-heading" className="font-display text-lg font-bold text-[#17232D]">
            New module? Register it with its STEP file
          </h2>
          <p className="mt-1 text-xs text-[#647586]">
            No DXF file in the parts library matched this part, so it was inspected image-only (DETECTION ONLY). If it
            is a new module, upload its STEP file once: every face with holes or openings is converted into a DXF file
            and added to the parts library (faces already there are skipped). This photo, and every later photo of
            the module, is then compared against its DXF file automatically.
          </p>

          {added ? (
            <div className="mt-4 space-y-3">
              <div role="status" className="flex items-start gap-2 text-sm text-[#1F7A4D]">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>
                  <strong>{added.part}</strong> registered: {added.added.length} DXF file(s) —{' '}
                  {added.added.map((v) => `${v.file} (${v.face}, ${v.holes} holes, ${v.openings} openings)`).join(', ')}.
                </span>
              </div>
              {added.skipped.length > 0 && (
                <ul className="list-disc pl-5 text-xs text-[#647586]">
                  {added.skipped.map((s) => (
                    <li key={s.view}>
                      {s.face}: {s.reason}
                    </li>
                  ))}
                </ul>
              )}
              <button
                type="button"
                onClick={onAddedRerun}
                className="rounded-md bg-[#087E8B] px-4 py-2 text-sm font-semibold text-white hover:bg-[#066875]"
              >
                Re-run this inspection
              </button>
            </div>
          ) : (
            <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-end">
              <input
                ref={inputRef}
                type="file"
                accept=".step,.stp"
                className="hidden"
                onChange={(e) => pick(e.target.files?.[0])}
              />
              <button
                type="button"
                onClick={() => inputRef.current?.click()}
                className="inline-flex items-center gap-1.5 rounded-md border border-[#DCE3E8] bg-[#FFFFFF] px-3.5 py-2 text-xs font-medium text-[#17232D] hover:border-[#087E8B]"
              >
                <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="max-w-[16rem] truncate">{step ? step.name : 'Upload STEP File'}</span>
              </button>
              <label className="flex flex-col text-xs text-[#647586]">
                Module name
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  maxLength={64}
                  className="mt-1 rounded-md border border-[#DCE3E8] bg-white px-3 py-2 font-mono text-sm text-[#17232D]"
                  placeholder="e.g. bracket-A12"
                />
              </label>
              <button
                type="button"
                disabled={!step || !name.trim() || busy}
                onClick={submit}
                className="inline-flex items-center gap-1.5 rounded-md bg-[#087E8B] px-4 py-2 text-sm font-semibold text-white hover:bg-[#066875] disabled:opacity-50"
              >
                {busy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
                {busy ? 'Converting STEP file to DXF…' : 'Register module'}
              </button>
            </div>
          )}

          {error && (
            <div role="alert" className="mt-3 flex items-start gap-2 text-xs text-[#DC5454]">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{error}</span>
            </div>
          )}
        </div>
      </div>
    </section>
  );
};
