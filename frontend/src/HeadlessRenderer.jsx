import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import HeadlessPage from './components/HeadlessPage';
import { usePreparedDocument } from './rendering/usePreparedDocument';
import { useStore } from './store';
import { getPageIndices } from './utils/canvasPages';
import { describeFailure } from './rendering/readiness';
import { getPrintJobCount, getRenderPixelCount, MAX_PRINT_JOBS, MAX_RENDER_PIXELS } from './utils/batchData';


export default function HeadlessRenderer() {
  const [fontsReady, setFontsReady] = useState(false);
  const [fontError, setFontError] = useState(null);
  useEffect(() => {
    window.__CATLABEL_HEADLESS_VERSION__ = 1;
    window.__CATLABEL_RENDER_STREAM_VERSION__ = 1;
    let active = true;
    // The default font is one of the settings.
    const { fetchFonts, fetchSettings } = useStore.getState();
    Promise.all([fetchFonts(), fetchSettings()]).then((loaded) => {
      if (!active) return;
      if (loaded.includes(false)) setFontError(new Error('The fonts for the label could not be loaded.'));
      setFontsReady(true);
    });
    return () => { active = false; };
  }, []);
  const [payload, setPayload] = useState(() => window.__INJECTED_PAYLOAD__ || null);
  useEffect(() => {
    if (payload) return undefined;

    const intervalId = window.setInterval(() => {
      if (window.__INJECTED_PAYLOAD__) {
        window.clearInterval(intervalId);
        setPayload(window.__INJECTED_PAYLOAD__);
      }
    }, 100);

    return () => {
      window.clearInterval(intervalId);
    };
  }, [payload]);

  return payload && fontsReady ? <HeadlessJob payload={payload} initialError={fontError} /> : null;
}

const NO_DESIGN = {};

function HeadlessJob({ payload, initialError }) {
  const [currentIndex, setCurrentIndex] = useState(0);
  const resultsRef = useRef([]);
  const pendingFrameRef = useRef(null);
  const ownedAckRef = useRef(null);
  const completedRef = useRef(false);
  useEffect(() => {
    completedRef.current = false;
    return () => {
      completedRef.current = true;
      if (window.__CATLABEL_RENDER_FRAME__ === pendingFrameRef.current) delete window.__CATLABEL_RENDER_FRAME__;
      if (window.__CATLABEL_ACK_RENDER_FRAME__ === ownedAckRef.current) delete window.__CATLABEL_ACK_RENDER_FRAME__;
      pendingFrameRef.current = null;
      ownedAckRef.current = null;
      resultsRef.current = [];
    };
  }, []);

  const markDone = useCallback((images, error = null) => {
    if (window.__CATLABEL_RENDER_FRAME__ === pendingFrameRef.current) delete window.__CATLABEL_RENDER_FRAME__;
    if (window.__CATLABEL_ACK_RENDER_FRAME__ === ownedAckRef.current) delete window.__CATLABEL_ACK_RENDER_FRAME__;
    pendingFrameRef.current = null;
    ownedAckRef.current = null;
    resultsRef.current = [];
    window.__RENDERED_IMAGES__ = images;
    window.__RENDER_ERROR__ = error ? String(error.message || error) : null;
    if (!document.getElementById('render-done')) {
      const doneMarker = document.createElement('div');
      doneMarker.id = 'render-done';
      doneMarker.style.opacity = '0';
      document.body.appendChild(doneMarker);
    }
  }, []);

  const renderPlan = useMemo(() => {
    if (initialError) return { jobs: [], error: initialError };
    if (!payload) return { jobs: [], error: null };

    const canvasState = payload.canvas_state || {};
    const pages = getPageIndices(canvasState, { includeCurrent: false });
    const variablesCollection = payload.variables_collection?.length ? payload.variables_collection : [{}];
    const copies = Math.max(1, Number(payload.copies) || 1);
    const jobCount = getPrintJobCount({
      records: variablesCollection.length,
      copies,
      pages: pages.length
    });

    if (jobCount > MAX_PRINT_JOBS) {
      return {
        jobs: [],
        error: new Error(
          `The render request contains ${jobCount.toLocaleString()} jobs; the limit is ${MAX_PRINT_JOBS.toLocaleString()}.`
        )
      };
    }
    const renderPixels = getRenderPixelCount({
      width: canvasState.width,
      height: canvasState.height,
      jobs: jobCount
    });
    if (renderPixels > MAX_RENDER_PIXELS) {
      return {
        jobs: [],
        error: new Error('The render request exceeds the safe in-memory pixel limit.')
      };
    }

    const jobs = [];
    variablesCollection.forEach((record, recordIndex) => {
      for (let copyIndex = 0; copyIndex < copies; copyIndex += 1) {
        pages.forEach((pageIndex) => {
          jobs.push({
            id: `job-${recordIndex}-${copyIndex}-${pageIndex}`,
            recordIndex,
            pageIndex,
            record
          });
        });
      }
    });

    return { jobs, error: null };
  }, [payload, initialError]);
  const renderJobs = renderPlan.jobs;

  useEffect(() => {
    window.__RENDERED_IMAGES__ = [];
    window.__RENDER_ERROR__ = null;

    const doneMarker = document.getElementById('render-done');
    if (doneMarker) {
      doneMarker.remove();
    }
  }, []);

  useEffect(() => {
    if (payload && renderJobs.length === 0) {
      markDone([], renderPlan.error);
    }
  }, [markDone, renderJobs.length, renderPlan.error, payload]);

  const handlePageReady = useCallback((b64) => {
    if (completedRef.current || pendingFrameRef.current) return;
    if (payload.stream_output === true) {
      const frame = Object.freeze({ index: currentIndex, total: renderJobs.length, payload: b64 });
      pendingFrameRef.current = frame;
      window.__CATLABEL_RENDER_FRAME__ = frame;
      const acknowledge = (index) => {
        if (completedRef.current || pendingFrameRef.current !== frame || index !== frame.index) return false;
        pendingFrameRef.current = null;
        delete window.__CATLABEL_RENDER_FRAME__;
        if (index + 1 === renderJobs.length) {
          completedRef.current = true;
          markDone([]);
        } else {
          // Remove the callback too: its closure owns the prior page's data URL.
          if (window.__CATLABEL_ACK_RENDER_FRAME__ === acknowledge) delete window.__CATLABEL_ACK_RENDER_FRAME__;
          ownedAckRef.current = null;
          setCurrentIndex(index + 1);
        }
        return true;
      };
      ownedAckRef.current = acknowledge;
      window.__CATLABEL_ACK_RENDER_FRAME__ = acknowledge;
      return;
    }
    const next = [...resultsRef.current, b64];
    resultsRef.current = next;

    if (next.length === renderJobs.length) {
      completedRef.current = true;
      markDone(next);
      return;
    }

    setCurrentIndex((idx) => idx + 1);
  }, [currentIndex, markDone, payload.stream_output, renderJobs.length]);

  const handleError = useCallback((error) => {
    if (completedRef.current) return;
    completedRef.current = true;
    markDone([], error);
  }, [markDone]);

  const activeJob = renderJobs[currentIndex];
  const handlePageError = useCallback((error) => {
    handleError(describeFailure(error, activeJob, payload.variables_collection?.length));
  }, [activeJob, handleError, payload.variables_collection]);

  const prepared = usePreparedDocument(activeJob ? payload.canvas_state || NO_DESIGN : null, payload.variables_collection, handleError);

  if (!payload || renderJobs.length === 0) {
    return null;
  }

  return (
    <div style={{ position: 'absolute', top: '-9999px', left: '-9999px', pointerEvents: 'none' }}>
      {prepared && activeJob && (
        <HeadlessPage
          key={activeJob.id}
          state={prepared}
          record={activeJob.record}
          pageIndex={activeJob.pageIndex}
          onReady={handlePageReady}
          onError={handlePageError}
        />
      )}
    </div>
  );
}
