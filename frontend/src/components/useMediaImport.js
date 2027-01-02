import { useCallback, useEffect, useRef, useState } from 'react';
import { useStore } from '../store';
import { apiJson, isObjectPayload } from '../utils/apiClient';
import { getPageIndices } from '../utils/canvasPages';
import limits from '../../../catlabel/data/resource_limits.json';

const replacedMessage = 'Another design was opened during the import, so nothing was added. Choose the file again when ready.';
const isSameDesign = (state, captured) => state.documentSessionId === captured.documentSessionId;

const readFile = (file, signal) => new Promise((resolve, reject) => {
  const reader = new FileReader();
  const finish = (error, value) => {
    clearTimeout(timer);
    signal.removeEventListener('abort', cancel);
    reader.onload = reader.onerror = reader.onabort = null;
    if (reader.readyState === 1) reader.abort();
    if (error) reject(error); else resolve(value);
  };
  const cancel = () => finish(signal.reason);
  const timer = setTimeout(() => finish(new Error('Reading the image timed out.')), 30_000);
  signal.addEventListener('abort', cancel, { once: true });
  reader.onload = () => typeof reader.result === 'string' ? finish(null, reader.result) : finish(new Error('The image could not be read.'));
  reader.onerror = () => finish(new Error('The image could not be read.'));
  reader.onabort = () => finish(new Error('Image reading was cancelled.'));
  if (signal.aborted) cancel(); else {
    try { reader.readAsDataURL(file); } catch (error) { finish(error); }
  }
});

const imageDimensions = (source, signal) => new Promise((resolve, reject) => {
  const image = new window.Image();
  const finish = (error, value) => {
    clearTimeout(timer);
    signal.removeEventListener('abort', cancel);
    image.onload = image.onerror = null;
    image.src = '';
    if (error) reject(error); else resolve(value);
  };
  const cancel = () => finish(signal.reason);
  const timer = setTimeout(() => finish(new Error('An imported image timed out while loading.')), 8_000);
  signal.addEventListener('abort', cancel, { once: true });
  image.onload = () => {
    const width = image.naturalWidth, height = image.naturalHeight;
    if (!Number.isSafeInteger(width) || !Number.isSafeInteger(height) || width <= 0 || height <= 0
      || width > limits.max_dimension || height > limits.max_dimension || width * height > limits.max_render_pixels) {
      finish(new Error('An imported image exceeds the supported dimensions.'));
    } else finish(null, { width, height });
  };
  image.onerror = () => finish(new Error('An imported image could not be decoded. Nothing was added.'));
  if (signal.aborted) cancel(); else image.src = source;
});

const validPdfImages = value => {
  if (!isObjectPayload(value) || !Array.isArray(value.images) || !value.images.length || value.images.length > limits.max_print_jobs) return false;
  let bytes = 0;
  return value.images.every(source => {
    if (typeof source !== 'string' || !source.startsWith('data:image/png;base64,')
      || source.length > 4 * Math.ceil(limits.max_image_bytes / 3) + 22) return false;
    bytes += source.length;
    return bytes <= limits.max_request_bytes;
  });
};

export default function useMediaImport() {
  const task = useRef(null);
  const [status, setStatus] = useState({ busy: false, message: '', error: '' });
  const clear = useCallback(() => setStatus(current => current.busy ? current : { busy: false, message: '', error: '' }), []);
  useEffect(() => {
    const unsubscribe = useStore.subscribe(state => {
      const active = task.current;
      if (active && !isSameDesign(state, active.captured)) active.controller.abort(new Error(replacedMessage));
    });
    return () => {
      unsubscribe();
      const active = task.current; task.current = null;
      active?.controller.abort(new Error('Import cancelled because the editor closed.'));
    };
  }, []);

  const importFile = async (event, kind) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file || task.current) return;
    const captured = useStore.getState();
    const active = { captured, controller: new AbortController() };
    task.current = active;
    setStatus({ busy: true, message: kind === 'pdf' ? 'Converting PDF…' : 'Reading image…', error: '' });
    try {
      const sizeLimit = kind === 'pdf' ? limits.max_upload_bytes : limits.max_image_bytes;
      if (file.size > sizeLimit) throw new Error(`The file exceeds the ${sizeLimit / 1024 / 1024} MiB import limit.`);
      let sources, dpi = null;
      if (kind === 'pdf') {
        const body = new FormData(); body.append('file', file);
        // At the resolution of the design, a page has its real size on the label.
        dpi = Math.min(600, Math.max(72, captured.currentDpi));
        const response = await apiJson(`/api/pdf/convert?dpi=${dpi}`, { method: 'POST', body, signal: active.controller.signal }, {
          timeoutMs: 120_000, validate: validPdfImages, validationMessage: 'The PDF conversion response was invalid. Nothing was added.'
        });
        sources = response.images;
      } else sources = [await readFile(file, active.controller.signal)];
      if (task.current !== active || active.controller.signal.aborted) throw active.controller.signal.reason || new Error('Import cancelled.');
      const many = sources.length > 1;
      setStatus({ busy: true, message: many ? `Preparing ${sources.length} pages…` : 'Preparing the picture…', error: '' });
      let pixels = 0;
      const pictures = [];
      for (const [index, source] of sources.entries()) {
        const dimensions = await imageDimensions(source, active.controller.signal);
        pixels += dimensions.width * dimensions.height;
        if (pixels > limits.max_render_pixels) throw new Error('These pages are too large to import together. Import fewer pages at a time.');
        pictures.push({ src: source, name: many ? `${file.name}, page ${index + 1}` : file.name, ...dimensions });
      }
      if (active.controller.signal.aborted) throw active.controller.signal.reason;
      const design = useStore.getState();
      if (!isSameDesign(design, captured)) throw new Error(replacedMessage);
      // Another printer may have changed the resolution since. The pages keep their real size.
      const scale = dpi ? design.currentDpi / dpi : 1;
      for (const picture of pictures) { picture.width *= scale; picture.height *= scale; }
      // Deleting a label gives the ones after it other numbers, so take the one in view then.
      const isRenumbered = getPageIndices(design).length < getPageIndices(captured).length;
      // Nothing is added before every page could be read, so that one Undo removes them all.
      const isReduced = design.addPictures(pictures, isRenumbered ? design.currentPage : captured.currentPage);
      useStore.getState().showElementSettings({ isNew: true });
      const added = many ? `${pictures.length} pages added, each on a label of its own` : `${file.name} added`;
      setStatus({ busy: false, message: `${added}${isReduced ? ', and reduced to fit' : ''}.`, error: '' });
    } catch (error) {
      if (task.current === active) setStatus({ busy: false, message: '', error: error?.message || 'Import failed. Nothing was added.' });
    } finally {
      if (task.current === active) task.current = null;
    }
  };
  return { ...status, clear, importImage: event => importFile(event, 'image'), importPdf: event => importFile(event, 'pdf'),
    cancel: () => task.current?.controller.abort(new Error('Import cancelled before adding anything to the canvas.')) };
}
