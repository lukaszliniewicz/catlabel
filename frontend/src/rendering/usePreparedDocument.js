import { useEffect, useState } from 'react';
import { withDots } from '../domain/geometry';
import { buildLabelTemplateMarkup } from '../domain/templates';
import { useStore } from '../store';
import { getPageIndices, getPageLayout } from '../utils/canvasPages';
import { prepareRenderFonts } from './readiness';
import { fitTexts } from './textFit';

const FONT_TIMEOUT_MS = 20_000;

/** Do to a design what the editor does before it shows one, once its fonts are there to measure with. */
const prepare = (state, records, defaultFont) => {
  const width = Math.max(1, Number(state.width) || 384), height = Math.max(1, Number(state.height) || 384);
  return {
    ...state,
    items: fitTexts((state.items || []).map(item => withDots(item, width, height)), records, defaultFont),
    // Older designs have their only template beside the pages instead of on the first one.
    pageLayouts: getPageIndices(state, { includeCurrent: false }).map(index => getPageLayout(state, index)).map(layout => layout.activeTemplate?.id
      ? { ...layout, htmlContent: buildLabelTemplateMarkup({ template_id: layout.activeTemplate.id, params: layout.activeTemplate.params || {}, width, height }) }
      : layout)
  };
};

/** Return a design that is ready to be drawn for any of its rows, or null until then. */
export function usePreparedDocument(state, records, onError) {
  const defaultFont = useStore(({ settings }) => settings?.default_font);
  const [prepared, setPrepared] = useState(null);
  useEffect(() => {
    if (!state) return undefined;
    let isActive = true;
    const fail = error => { if (isActive) { isActive = false; onError(error); } };
    const timer = setTimeout(() => fail(new Error('Label fonts did not load within 20 seconds.')), FONT_TIMEOUT_MS);
    prepareRenderFonts(state.items, defaultFont)
      .then(() => { if (isActive) setPrepared({ state, records, defaultFont, document: prepare(state, records, defaultFont) }); })
      .catch(fail)
      .finally(() => clearTimeout(timer));
    return () => { isActive = false; clearTimeout(timer); };
  }, [state, records, defaultFont, onError]);
  const isCurrent = prepared?.state === state && prepared?.records === records && prepared?.defaultFont === defaultFont;
  return state && isCurrent ? prepared.document : null;
}
