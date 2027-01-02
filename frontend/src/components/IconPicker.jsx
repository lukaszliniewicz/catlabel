import React, { useEffect, useMemo, useRef, useState } from 'react';
import { icons } from 'lucide-react';
import Dialog, { Field } from './Dialog';
import SearchInput from './SearchInput';
import { secondaryButton } from './styles';

const ICONS = Object.keys(icons).sort().map(name => ({ name, words: name.replace(/([a-z])(?=[A-Z0-9])/g, '$1 ').toLowerCase().split(' ') }));
const PAGE_SIZE = 80;
const ICON_SIZE = 240; // Only for programs that ask how large a drawing is.

/** Find the icons whose name has every word in it. Those with a word that begins like that come first. */
const findIcons = search => {
  const wanted = search.toLowerCase().split(/[\s-]+/).filter(Boolean);
  const found = ICONS.filter(({ name }) => wanted.every(word => name.toLowerCase().includes(word)));
  const isClose = ({ name, words }) => wanted.every(word => words.some(part => part.startsWith(word))) || name.toLowerCase().startsWith(wanted.join(''));
  return [...found.filter(isClose), ...found.filter(icon => !isClose(icon))].map(({ name }) => name);
};

export default function IconPicker({ onClose, onSelect }) {
  const [searchTerm, setSearchTerm] = useState('');
  const [selectedIcon, setSelectedIcon] = useState(null);
  const [page, setPage] = useState(0);
  const svgRef = useRef(null);

  const iconNames = useMemo(() => findIcons(searchTerm), [searchTerm]);
  const pageCount = Math.max(1, Math.ceil(iconNames.length / PAGE_SIZE));
  const visibleNames = iconNames.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);

  useEffect(() => {
    if (!selectedIcon) return undefined;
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

      // Every place for an icon is square, and a flat icon would be stretched to fill it.
      const side = Math.max(maxX - minX, maxY - minY);
      const [x, y] = [(minX + maxX - side) / 2, (minY + maxY - side) / 2];
      svgElement.setAttribute('viewBox', `${x} ${y} ${side} ${side}`);
      svgElement.setAttribute('width', ICON_SIZE);
      svgElement.setAttribute('height', ICON_SIZE);
      // Icons have always been white behind, so that they can also lie on black.
      const paper = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
      for (const [name, value] of Object.entries({ x, y, width: side, height: side, fill: 'white', stroke: 'none' })) {
        paper.setAttribute(name, value);
      }
      svgElement.prepend(paper);
      onSelect(`data:image/svg+xml;base64,${btoa(svgElement.outerHTML)}`);
      paper.remove();
    });

    return () => cancelAnimationFrame(frame);
  }, [selectedIcon, onSelect]);

  return <Dialog title="Choose an icon" width="max-w-2xl" onClose={onClose} footer={<>
    <p role="status" className="flex-1 self-center text-sm">{iconNames.length === 0 ? 'No icon found' : `${iconNames.length} icons, page ${page + 1} of ${pageCount}`}</p>
    <button type="button" disabled={page === 0} onClick={() => setPage(page - 1)} className={secondaryButton}>Previous</button>
    <button type="button" disabled={page + 1 >= pageCount} onClick={() => setPage(page + 1)} className={secondaryButton}>Next</button>
  </>}>
    <Field label="Search by name">
      <SearchInput value={searchTerm} onChange={value => { setSearchTerm(value); setPage(0); }} />
    </Field>
    {iconNames.length === 0 && <p className="text-sm">No icon has this name. Try a simpler English word, such as “box” or “leaf”.</p>}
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
