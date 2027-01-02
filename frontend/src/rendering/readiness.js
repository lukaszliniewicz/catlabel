import { fontFamily } from '../domain/fonts';
import { apiBlob } from '../utils/apiClient';

// Readiness belongs to one immutable render job. Never reuse it across snapshots.
export function createRenderReadiness() {
  const resources = new Map();
  const waiters = new Set();
  let scheduled = false;
  const check = () => {
    scheduled = false;
    const error = [...resources.values()].find((resource) => resource.error)?.error;
    const pending = [...resources.values()].some((resource) => !resource.ready);
    if (!error && pending) return;
    for (const waiter of [...waiters]) waiter.finish(error);
  };
  const schedule = () => {
    if (!scheduled) {
      scheduled = true;
      queueMicrotask(check);
    }
  };
  return {
    set(token, ready, error = null) { resources.set(token, { ready, error }); schedule(); },
    remove(token) { resources.delete(token); schedule(); },
    wait(signal) {
      return new Promise((resolve, reject) => {
        const waiter = {
          finish(error) {
            waiters.delete(waiter);
            signal?.removeEventListener('abort', abort);
            if (error) reject(error); else resolve();
          }
        };
        const abort = () => waiter.finish(new Error('Label rendering was cancelled.'));
        if (signal?.aborted) { abort(); return; }
        waiters.add(waiter);
        signal?.addEventListener('abort', abort, { once: true });
        schedule();
      });
    }
  };
}

export const REMOTE_IMAGE = 'Pictures from websites cannot be printed. Save the picture and add it with "Upload image".';
export const isRemoteImage = (src) => {
  if (!/^(https?:)?\/\//i.test(src)) return false;
  try { return new URL(src, window.location.href).origin !== window.location.origin; } catch { return true; }
};

export function loadRenderImage(src, signal) {
  if (isRemoteImage(src)) return Promise.reject(new Error(REMOTE_IMAGE));
  if (src.startsWith('catlabel://artifacts/')) return loadManagedImage(src, signal);
  return new Promise((resolve, reject) => {
    const image = new window.Image();
    let settled = false;
    const finish = (error) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      image.onload = null;
      image.onerror = null;
      signal?.removeEventListener('abort', abort);
      if (error) reject(error); else resolve(image);
    };
    const abort = () => finish(new Error('Image rendering was cancelled.'));
    const timer = setTimeout(() => finish(new Error('A label image did not load within 8 seconds.')), 8_000);
    image.onload = () => finish(null);
    image.onerror = () => finish(new Error('A label image could not be loaded.'));
    if (signal?.aborted) { abort(); return; }
    signal?.addEventListener('abort', abort, { once: true });
    image.src = src;
  });
}

async function loadManagedImage(src, signal) {
  const assetId = encodeURIComponent(src.split('/').at(-1));
  const blob = await apiBlob(`/api/assets/${assetId}`, { signal }, {
    timeoutMs: 8_000, fallback: 'The design image could not be loaded.'
  });
  if (signal?.aborted) throw signal.reason;
  const objectUrl = URL.createObjectURL(blob);
  try {
    return await loadRenderImage(objectUrl, signal);
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}

/** Wait until the browser has painted. It paints nothing in a tab that is not in view, so do not wait there. */
export const nextPaint = () => new Promise((resolve) => {
  let frame;
  const finish = () => {
    cancelAnimationFrame(frame);
    document.removeEventListener('visibilitychange', finish);
    resolve();
  };
  if (document.hidden) { resolve(); return; }
  document.addEventListener('visibilitychange', finish);
  frame = requestAnimationFrame(finish);
});

/** Load the fonts that a design uses, so that text is measured and drawn with them. */
export async function prepareRenderFonts(items, defaultFont) {
  if (!document.fonts) return;
  const requests = new Set([`normal 400 16px ${fontFamily(defaultFont)}`]);
  const collect = (entries) => entries.forEach((item) => {
    requests.add(`${item.italic ? 'italic' : 'normal'} ${Number(item.weight) || 700} 16px ${fontFamily(item.font, defaultFont)}`);
    if (Array.isArray(item.children)) collect(item.children);
  });
  collect(items || []);
  await Promise.all([...requests].map((font) => document.fonts.load(font)));
  await document.fonts.ready;
}

/** Say which label a batch could not draw. */
export const describeFailure = (error, { recordIndex, pageIndex }, recordCount) => (
  recordCount > 1 ? new Error(`Row ${recordIndex + 1}, label ${pageIndex + 1}: ${error.message}`, { cause: error }) : error
);
