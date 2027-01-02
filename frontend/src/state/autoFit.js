import { fitTexts } from '../rendering/textFit';

const TRIGGERS = ['items', 'batchRecords', 'settings', 'fontsVersion'];

/** Keep text that follows its box at the right size, whatever changed it, within the same update. */
export const withAutoFit = (config) => (set, get, api) => config((args, replace, options) => set(state => {
  const patch = typeof args === 'function' ? args(state) : args;
  if (!patch || !TRIGGERS.some(key => key in patch && patch[key] !== state[key])) return patch;
  const { items, batchRecords, settings } = { ...state, ...patch };
  if (!items) return patch;
  const fitted = fitTexts(items, batchRecords, settings?.default_font);
  return fitted === items ? patch : { ...patch, items: fitted };
}, replace, options), get, api);
