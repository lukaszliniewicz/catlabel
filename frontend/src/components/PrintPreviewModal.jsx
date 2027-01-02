import React, { useEffect, useState } from 'react';
import { useStore } from '../store';
import { apiBlob } from '../utils/apiClient';
import Dialog from './Dialog';
import { hintClass } from './styles';

const ROOM_PX = 720;

/** Show the current label as the dots that the printer burns. */
export default function PrintPreviewModal({ onClose }) {
  const dither = useStore(state => state.dither);
  const setDither = useStore(state => state.setDither);
  const getStageB64 = useStore(state => state.getStageB64);
  const [label, setLabel] = useState(null);
  const [picture, setPicture] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let isOpen = true;
    getStageB64().then(image => { if (isOpen) setLabel(image); }, reason => { if (isOpen) setError(reason.message); });
    return () => { isOpen = false; };
  }, [getStageB64]);

  useEffect(() => {
    if (!label) return undefined;
    const controller = new AbortController();
    let url;
    apiBlob('/api/print/preview', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: controller.signal,
      body: JSON.stringify({ image: label, dither })
    }, { fallback: 'The preview could not be made.' }).then(blob => {
      if (controller.signal.aborted) return;
      url = URL.createObjectURL(blob);
      setPicture({ url });
    }).catch(reason => { if (!controller.signal.aborted) setError(reason.message); });
    return () => { controller.abort(); if (url) URL.revokeObjectURL(url); };
  }, [label, dither]);

  // Only whole steps keep all dots the same size.
  const enlargement = Math.max(1, Math.floor(ROOM_PX / (picture?.width || ROOM_PX)));
  return <Dialog title="Preview in black and white" width="max-w-3xl" onClose={onClose}>
    {error && <p role="alert" className="text-sm text-red-700 dark:text-red-300">{error}</p>}
    <div className="grid min-h-40 place-items-center overflow-auto bg-neutral-200 p-4 dark:bg-neutral-800">
      {picture
        ? <img src={picture.url} alt="The label as the printer draws it" style={{ width: picture.width ? picture.width * enlargement : 'auto', maxWidth: 'none', imageRendering: 'pixelated' }}
          onLoad={event => { const { naturalWidth } = event.target; if (picture.width !== naturalWidth) setPicture({ ...picture, width: naturalWidth }); }} />
        : !error && <p role="status" className="text-sm">Drawing the label…</p>}
    </div>
    <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm">
      <input type="checkbox" checked={dither} onChange={event => setDither(event.target.checked)} className="size-4 accent-blue-700" />
      Dithering (best for photos)
    </label>
    <p className={hintClass}>{enlargement > 1 && `Shown ${enlargement} times as large. `}Dithering turns shades into patterns of dots, and leaves text and codes sharp. Printers that can print shades of grey do without the patterns.</p>
  </Dialog>;
}
