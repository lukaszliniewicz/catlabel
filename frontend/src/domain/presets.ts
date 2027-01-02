/** Name a label size without repeating its measurements, which stand beside it. */
export const presetTitle = ({ name }: { name: string }): string => (
  name.replace(/\s*\(?\b[\d.]+\s*[x×]\s*[\d.]+\s*mm\)?/gi, '').replace(/[\s:,]+$/, '').trim() || name
);
