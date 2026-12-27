// Per-effect defaults. Use ?quality=low for a direct render, or ?bloom=0&focus=0&grade=0.
export const LIGHT_LAYER = 1;
export const cinema = {
  bloom: { enabled: true, strength: .34, radius: .48, threshold: .047, scale: .5 },
  focus: { enabled: true, range: 9, radius: 3.4, fallback: 6 },
  grade: { enabled: true, warmth: .57, vignette: .37 },
};
