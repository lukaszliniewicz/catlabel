import React, { useState, useRef, useEffect } from 'react';
import { icons } from 'lucide-react';
import Dialog, { Field } from './Dialog';
import { inputClass, secondaryButton } from './styles';

const ICON_NAMES = Object.keys(icons).sort();
const PAGE_SIZE = 80;

export default function IconPicker({ onClose, onSelect }) {
  const [searchTerm, setSearchTerm] = useState('');
  const [selectedIcon, setSelectedIcon] = useState(null);
  const [page, setPage] = useState(0);
  const svgRef = useRef(null);

  const iconNames = ICON_NAMES.filter(name => name.toLowerCase().includes(searchTerm.toLowerCase()));
  const pageCount = Math.max(1, Math.ceil(iconNames.length / PAGE_SIZE));
  const visibleNames = iconNames.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);

  useEffect(() => {
    if (!selectedIcon) return;
    
    let cancelled = false;
    const frame = requestAnimationFrame(() => {
      const svgElement = svgRef.current?.querySelector('svg');
      if (!svgElement) return;

      if (!svgElement.getAttribute('xmlns')) {
        svgElement.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
      }

      // Ensure SVG is temporarily visible to calculate BBox
      svgElement.style.display = 'block';
      svgElement.style.position = 'absolute';
      svgElement.style.visibility = 'hidden';
      document.body.appendChild(svgElement);
      
      let bbox;
      try {
        bbox = svgElement.getBBox();
      } catch (_error) {
        bbox = { x: 0, y: 0, width: 24, height: 24 };
      }
      
      // Put it back
      svgRef.current.appendChild(svgElement);
      svgElement.style.display = '';
      svgElement.style.position = '';
      svgElement.style.visibility = '';

      const strokeWidth = 2; // default strokeWidth
      const pad = strokeWidth;
      
      const minX = Math.max(0, bbox.x - pad);
      const minY = Math.max(0, bbox.y - pad);
      const maxX = Math.min(24, bbox.x + bbox.width + pad);
      const maxY = Math.min(24, bbox.y + bbox.height + pad);

      const cropW = maxX - minX;
      const cropH = maxY - minY;

      svgElement.setAttribute('viewBox', `${minX} ${minY} ${cropW} ${cropH}`);
      
      const TARGET_RES = 800;
      const scale = TARGET_RES / Math.max(cropW, cropH);
      const finalW = cropW * scale;
      const finalH = cropH * scale;

      svgElement.setAttribute('width', finalW);
      svgElement.setAttribute('height', finalH);

      const svgData = new XMLSerializer().serializeToString(svgElement);
      
      const img = new Image();
      img.onload = () => {
        if (cancelled) return;
        const finalCanvas = document.createElement("canvas");
        finalCanvas.width = finalW;
        finalCanvas.height = finalH;
        const finalCtx = finalCanvas.getContext("2d");
        
        finalCtx.fillStyle = 'white';
        finalCtx.fillRect(0, 0, finalW, finalH);
        finalCtx.drawImage(img, 0, 0, finalW, finalH);
        
        onSelect(finalCanvas.toDataURL("image/png"));
      };
      img.src = "data:image/svg+xml;base64," + btoa(svgData);
    });

    return () => { cancelled = true; cancelAnimationFrame(frame); };
  }, [selectedIcon, onSelect]);

  return <Dialog title="Choose an icon" width="max-w-2xl" onClose={onClose} footer={<>
    <p role="status" className="flex-1 self-center text-sm">{iconNames.length} icons, page {page + 1} of {pageCount}</p>
    <button type="button" disabled={page === 0} onClick={() => setPage(page - 1)} className={secondaryButton}>Previous</button>
    <button type="button" disabled={page + 1 >= pageCount} onClick={() => setPage(page + 1)} className={secondaryButton}>Next</button>
  </>}>
    <Field label="Search by name">
      <input type="search" value={searchTerm} onChange={event => { setSearchTerm(event.target.value); setPage(0); }} className={inputClass} />
    </Field>
    <div className="grid grid-cols-6 sm:grid-cols-8 md:grid-cols-10 gap-4">
      {visibleNames.map((name) => {
        const IconComponent = icons[name];
        return (
          <button
            key={name}
            onClick={() => setSelectedIcon(name)}
            className="flex flex-col items-center gap-2 p-3 rounded-lg hover:bg-neutral-100 dark:hover:bg-neutral-800 transition-colors group"
            title={name}
            aria-label={name}
          >
            <IconComponent className="text-neutral-700 dark:text-neutral-300 group-hover:scale-110 transition-transform" size={24} strokeWidth={2} />
          </button>
        );
      })}
    </div>
    {selectedIcon && (
      <div ref={svgRef} className="hidden">
        {React.createElement(icons[selectedIcon], { size: 24, color: "black", strokeWidth: 2 })}
      </div>
    )}
  </Dialog>;
}
