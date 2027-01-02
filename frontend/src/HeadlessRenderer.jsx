import React, { useCallback, useEffect, useRef, useState } from 'react';
import HeadlessPage from './components/HeadlessPage';
import { describeFailure } from './rendering/readiness';
import { usePreparedDocument } from './rendering/usePreparedDocument';
import { useStore } from './store';
import { getPageIndices } from './utils/canvasPages';

/** Find the nth label of a design: every page for the first row, then for the next. */
const findLabel = ({ canvas_state: design, variables_collection: records }, index) => {
  const pages = getPageIndices(design, { includeCurrent: false });
  const recordIndex = Math.floor(index / pages.length);
  return { index, design, records, recordIndex, pageIndex: pages[index % pages.length] };
};

/** Draw labels for the server, which opens one design and then asks for its labels one by one. */
export default function HeadlessRenderer() {
  const [label, setLabel] = useState(null);
  const answerRef = useRef(null);

  useEffect(() => {
    // The default font is one of the settings.
    const { fetchFonts, fetchSettings } = useStore.getState();
    const loading = Promise.all([fetchFonts(), fetchSettings()]);
    let request = null;
    window.__CATLABEL_RENDERER__ = {
      open(opened) { request = opened; },
      async draw(index) {
        if ((await loading).includes(false)) return { error: 'The fonts for the label could not be loaded.' };
        const label = findLabel(request, index);
        if (label.recordIndex >= label.records.length) return { error: `The design has no label ${index + 1}.` };
        return new Promise((resolve) => {
          answerRef.current = resolve;
          setLabel(label);
        });
      }
    };
    return () => { delete window.__CATLABEL_RENDERER__; };
  }, []);

  const showImage = useCallback((image) => answerRef.current({ image }), []);
  const showError = useCallback((error) => answerRef.current({ error: error.message }), []);
  const showPageError = useCallback(
    (error) => showError(describeFailure(error, label, label.records.length)), [label, showError]
  );
  const prepared = usePreparedDocument(label?.design, label?.records, showError);

  if (!prepared) return null;
  return (
    <div style={{ position: 'absolute', top: '-9999px', left: '-9999px', pointerEvents: 'none' }}>
      <HeadlessPage
        key={label.index}
        state={prepared}
        record={label.records[label.recordIndex]}
        pageIndex={label.pageIndex}
        onReady={showImage}
        onError={showPageError}
      />
    </div>
  );
}
