import React, { useState } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { itemKind } from '../../domain/items';
import { useStore } from '../../store';
import { getPageItems, getPageLayout } from '../../utils/canvasPages';
import { headingClass, hintClass } from '../styles';

const describe = item => {
  const text = item.type === 'group' ? `${item.children?.length || 0} inside`
    : String(item.text || item.data || item.name || '').replace(/\s+/g, ' ').slice(0, 64);
  return text ? `${itemKind(item)}: ${text}` : itemKind(item);
};

/** The objects on the label in view, for everybody who cannot or would rather not point at them. */
export default function CanvasObjectList() {
  const { items, currentPage, selectedIds, selectItem, revealSelection } = useStore(useShallow(state => ({
    items: state.items, currentPage: state.currentPage, selectedIds: state.selectedIds, selectItem: state.selectItem,
    revealSelection: state.revealSelection
  })));
  const isSmall = useStore(state => state.layout === 'small');
  const hasBackground = useStore(state => Boolean(getPageLayout(state, state.currentPage)?.htmlContent));
  const objects = getPageItems(items, currentPage);
  const [focusedId, setFocusedId] = useState(null);
  const active = objects.some(item => item.id === focusedId) ? focusedId
    : objects.find(item => selectedIds.includes(item.id))?.id || objects[0]?.id;
  const select = (event, item) => {
    selectItem(item.id, event.shiftKey || event.ctrlKey || event.metaKey);
    revealSelection();
  };
  const keyDown = (event, item, index) => {
    const target = { ArrowDown: (index + 1) % objects.length, ArrowUp: (index + objects.length - 1) % objects.length, Home: 0, End: objects.length - 1 }[event.key];
    if (target !== undefined) event.currentTarget.parentElement.children[target].focus();
    else if (event.key === 'Enter' || event.key === ' ') select(event, item);
    else return;
    event.preventDefault();
  };
  if (!objects.length) return !hasBackground && <p className={hintClass}>Nothing on this label yet. Choose something under Add or Templates.</p>;
  return <details open={!isSmall} className="border-b border-neutral-200 pb-4 dark:border-neutral-800">
    <summary className={`${headingClass} min-h-8 cursor-pointer content-center`}>On this label</summary>
    <div role="toolbar" aria-label="Objects on this label" aria-orientation="vertical" title="Hold Shift to select several" className="mt-1 max-h-40 overflow-y-auto">
      {objects.map((item, index) => <button key={item.id} type="button" aria-pressed={selectedIds.includes(item.id)}
        tabIndex={active === item.id ? 0 : -1} onFocus={() => setFocusedId(item.id)}
        className={`block min-h-9 w-full truncate px-2 text-left text-sm focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-blue-600 ${selectedIds.includes(item.id) ? 'bg-blue-50 font-medium text-blue-900 dark:bg-blue-950 dark:text-blue-100' : 'hover:bg-neutral-100 dark:hover:bg-neutral-800'}`}
        onClick={event => select(event, item)}
        onKeyDown={event => keyDown(event, item, index)}>{describe(item)}</button>)}
    </div>
  </details>;
}
