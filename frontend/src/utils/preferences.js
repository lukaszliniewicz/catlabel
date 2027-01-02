const KEY = 'catlabel_preferences_v1';
const THEMES = ['auto', 'light', 'dark'];
const PANELS = ['add', 'templates', 'data', 'projects', 'assistant', null];

/** Read how this browser likes the editor, without trusting what is stored. */
export const readPreferences = () => {
  let stored;
  try { stored = JSON.parse(localStorage.getItem(KEY)); } catch { /* Start with the defaults. */ }
  return {
    theme: THEMES.includes(stored?.theme) ? stored.theme : 'auto',
    dither: typeof stored?.dither === 'boolean' ? stored.dither : true,
    dockedPanel: PANELS.includes(stored?.dockedPanel) ? stored.dockedPanel : 'add'
  };
};

/** Keep them for the next visit. Without browser storage they last until the page closes. */
export const storePreferences = ({ theme, dither, dockedPanel }) => {
  try { localStorage.setItem(KEY, JSON.stringify({ theme, dither, dockedPanel })); } catch { /* See above. */ }
};
