/**
 * Single primary 3D hardware showcase specification.
 *
 * Derived directly by inspecting the circular machined flange component
 * shown in the read-only repository photographs (`photo7.png`, `photo8.png`,
 * `photo2.jpeg` from DevTeam-SVCE/PRODUCT_QUALITY_CHECK).
 *
 * Note: 2D photographs do not reveal hidden internal thicknesses or mating
 * assembly depths. Outer diameter, radial zones, and axial thicknesses below
 * are normalized illustrative showcase proportions, NOT dimensionally
 * verified CAD measurements.
 */

export interface ShowcaseHoleSpec {
  id: string;
  angleDeg: number; // Clockwise from +Y top (12 o'clock) in reference front face
  radiusRatio: number; // Fraction of outerRadius
  holeRadius: number;
  kind: 'peripheral_medium' | 'peripheral_small' | 'internal_lobe';
  sector: number;
}

export const FLANGE_GEOMETRY_SPEC = {
  outerRadius: 2.0,
  rimInnerRadius: 1.56,
  channelInnerRadius: 1.12,
  centralBoreRadius: 0.48,
  // Outer rim chord/radial notch observed between ~308 deg and ~348 deg
  notchStartDeg: 308,
  notchEndDeg: 348,
  notchFloorRadius: 1.56,
  // Illustrative axial depths (not measurable from 2D reference photos)
  baseWebThickness: 0.22,
  outerRimDepth: 0.48,
  centralHubDepth: 0.44,
  // 3 inward semi-circular scallop lobes inside the recessed channel wall
  internalLobeAnglesDeg: [64, 200, 276] as const,
  internalLobeRadius: 0.16,
  // 19 peripheral rim through-holes derived from photo7.png / photo8.png:
  // Sector 1 (11:38 - 1:50): 6 holes (4 med, 1 small, 1 med)
  // Sector 2 (3:05 - 6:10): 7 holes (5 med, 1 small, 1 med)
  // Sector 3 (7:25 - 9:42): 6 holes (4 med, 1 small, 1 med)
  peripheralHoles: [
    // Sector 1
    { id: 'PH-01', angleDeg: 353, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 1 },
    { id: 'PH-02', angleDeg: 6, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 1 },
    { id: 'PH-03', angleDeg: 19, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 1 },
    { id: 'PH-04', angleDeg: 33, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 1 },
    { id: 'PH-05', angleDeg: 45, radiusRatio: 0.89, holeRadius: 0.044, kind: 'peripheral_small', sector: 1 },
    { id: 'PH-06', angleDeg: 57, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 1 },
    // Sector 2
    { id: 'PH-07', angleDeg: 93, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 2 },
    { id: 'PH-08', angleDeg: 113, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 2 },
    { id: 'PH-09', angleDeg: 126, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 2 },
    { id: 'PH-10', angleDeg: 138, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 2 },
    { id: 'PH-11', angleDeg: 151, radiusRatio: 0.89, holeRadius: 0.044, kind: 'peripheral_small', sector: 2 },
    { id: 'PH-12', angleDeg: 164, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 2 },
    { id: 'PH-13', angleDeg: 186, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 2 },
    // Sector 3
    { id: 'PH-14', angleDeg: 223, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 3 },
    { id: 'PH-15', angleDeg: 237, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 3 },
    { id: 'PH-16', angleDeg: 249, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 3 },
    { id: 'PH-17', angleDeg: 261, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 3 },
    { id: 'PH-18', angleDeg: 273, radiusRatio: 0.89, holeRadius: 0.044, kind: 'peripheral_small', sector: 3 },
    { id: 'PH-19', angleDeg: 285, radiusRatio: 0.89, holeRadius: 0.068, kind: 'peripheral_medium', sector: 3 },
  ] as readonly ShowcaseHoleSpec[],
  // 3 mounting holes inside the internal scallop pockets (visible on rear face photo2.jpeg)
  internalPocketHoles: [
    { id: 'IH-01', angleDeg: 64, radiusRatio: 0.72, holeRadius: 0.052, kind: 'internal_lobe', sector: 1 },
    { id: 'IH-02', angleDeg: 200, radiusRatio: 0.72, holeRadius: 0.052, kind: 'internal_lobe', sector: 2 },
    { id: 'IH-03', angleDeg: 276, radiusRatio: 0.72, holeRadius: 0.052, kind: 'internal_lobe', sector: 3 },
  ] as readonly ShowcaseHoleSpec[],
} as const;

export function holePolarToXY(
  angleDeg: number,
  radius: number,
): { x: number; y: number } {
  // 0 deg = +Y (12 o'clock), clockwise
  const rad = (angleDeg * Math.PI) / 180;
  return {
    x: Math.sin(rad) * radius,
    y: Math.cos(rad) * radius,
  };
}
