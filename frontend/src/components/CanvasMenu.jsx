import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useStore } from '../store';
import { getPageItems } from '../utils/canvasPages';
import { CTRL } from '../utils/canvasShortcuts';

/** What a right click offers, in groups. Everything here has another place too. */
const entries = state => {
  const { selectedIds, items, currentPage, clipboard } = state;
  const item = selectedIds.length === 1 && items.find(({ id }) => id === selectedIds[0]);
  const onPage = getPageItems(items, currentPage);
  const paste = clipboard.items.length > 0 && ['Paste', state.paste, `${CTRL}V`];
  const groups = selectedIds.length ? [
    [['Cut', () => { state.copySelected(); state.deleteSelectedItems(); }, `${CTRL}X`], ['Copy', state.copySelected, `${CTRL}C`], paste,
      ['Duplicate', state.duplicateSelected, `${CTRL}D`]],
    [item && ['Forwards', () => state.moveItemZ('up')], item && ['Backwards', () => state.moveItemZ('down')],
      selectedIds.length > 1 && ['Group', state.groupSelected], item?.type === 'group' && ['Ungroup', state.ungroupSelected]],
    [['Delete', state.deleteSelectedItems, 'Delete']]
  ] : [
    [paste, onPage.length > 0 && ['Select all', () => state.selectItems(onPage.map(({ id }) => id)), `${CTRL}A`]],
    [['Clear label', () => state.clearPage(currentPage)], ['Duplicate label', () => state.duplicatePage(currentPage)]]
  ];
  return groups.map(group => group.filter(Boolean)).filter(group => group.length);
};

/** The menu of a right click on the label. */
export default function CanvasMenu({ x, y, onClose }) {
  const ref = useRef(null);
  const [groups] = useState(() => entries(useStore.getState()));
  const [place, setPlace] = useState({ left: x, top: y });
  useLayoutEffect(() => {
    const { width, height } = ref.current.getBoundingClientRect();
    setPlace({ left: Math.max(4, Math.min(x, window.innerWidth - width - 4)), top: Math.max(4, Math.min(y, window.innerHeight - height - 4)) });
    ref.current.querySelector('button').focus();
  }, [x, y]);
  useEffect(() => {
    const press = event => { if (!ref.current?.contains(event.target)) onClose(); };
    document.addEventListener('pointerdown', press, true);
    window.addEventListener('blur', onClose);
    window.addEventListener('wheel', onClose);
    return () => {
      document.removeEventListener('pointerdown', press, true);
      window.removeEventListener('blur', onClose);
      window.removeEventListener('wheel', onClose);
    };
  }, [onClose]);
  const keyDown = event => {
    event.stopPropagation(); // Arrows and Delete belong to the menu now, not to the label.
    const buttons = [...ref.current.querySelectorAll('button')];
    const index = buttons.indexOf(document.activeElement);
    const target = { ArrowDown: index + 1, ArrowUp: index - 1, Home: 0, End: -1 }[event.key];
    if (target !== undefined) buttons.at(target % buttons.length).focus();
    else if (event.key === 'Escape' || event.key === 'Tab') onClose();
    else return;
    event.preventDefault();
  };
  return createPortal(<div ref={ref} role="menu" aria-label="Actions" style={place} onKeyDown={keyDown} onContextMenu={event => event.preventDefault()}
    className="fixed z-100 w-56 border border-neutral-300 bg-white py-1 text-sm text-neutral-900 shadow-xl dark:border-neutral-700 dark:bg-neutral-900 dark:text-white">
    {groups.map(group => <div key={group[0][0]} role="group" className="border-b border-neutral-200 py-1 last:border-b-0 dark:border-neutral-800">
      {group.map(([label, run, keys]) => <button key={label} type="button" role="menuitem" tabIndex={-1} onClick={() => { onClose(); run(); }}
        className="flex min-h-9 w-full items-center justify-between px-4 text-left hover:bg-neutral-100 focus:bg-neutral-100 focus:outline-none dark:hover:bg-neutral-800 dark:focus:bg-neutral-800">
        {label}{keys && <span aria-hidden="true" className="text-neutral-600 dark:text-neutral-400">{keys}</span>}
      </button>)}
    </div>)}
  </div>, document.body);
}
