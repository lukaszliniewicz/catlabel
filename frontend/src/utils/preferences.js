const KEY = 'catlabel_preferences_v1';
const THEMES = ['auto', 'light', 'dark'];

/** Read how this browser likes the editor, without trusting what is stored. */
export const readPreferences = () => {
  let stored;
  try { stored = JSON.parse(localStorage.getItem(KEY)); } catch { /* Start with the defaults. */ }
  return {
    theme: THEMES.includes(stored?.theme) ? stored.theme : 'auto',
    dither: typeof stored?.dither === 'boolean' ? stored.dither : true
  };
};

/** Keep them for the next visit. Without browser storage they last until the page closes. */
export const storePreferences = ({ theme, dither }) => {
  try { localStorage.setItem(KEY, JSON.stringify({ theme, dither })); } catch { /* See above. */ }
};
