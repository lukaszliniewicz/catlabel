import React from 'react';
import { useStore } from '../store';
import { WORKSPACE_PAD, boundsOf, fillLabel } from '../domain/geometry';
import {
  AlignLeft, AlignCenter, AlignRight,
  AlignStartHorizontal, AlignCenterHorizontal, AlignEndHorizontal,
  Bold, Italic, Maximize, BoxSelect, WrapText, ArrowRightToLine,
  Copy, Group, Trash2, Ungroup
} from 'lucide-react';

const ToolbarButton = ({ icon: Icon, onClick, active, title, className = '' }) => (
  <button
    type="button"
    onClick={(e) => {
      e.stopPropagation();
      onClick();
    }}
    title={title}
    aria-label={title}
    aria-pressed={active}
    className={`p-1.5 rounded transition-colors ${
      active
        ? 'bg-blue-100 text-blue-700 dark:bg-blue-900/50 dark:text-blue-400'
        : 'text-neutral-600 dark:text-neutral-400 hover:bg-neutral-100 dark:hover:bg-neutral-700 hover:text-neutral-900 dark:hover:text-white'
    } ${className}`}
  >
    <Icon size={16} strokeWidth={2.5} />
  </button>
);

const Divider = () => <div className="mx-1 h-5 w-px bg-neutral-200 dark:bg-neutral-700" />;

const ACROSS = [['left', 'Align left', AlignLeft], ['center', 'Align centre', AlignCenter], ['right', 'Align right', AlignRight]];
const DOWN = [['top', 'Align top', AlignStartHorizontal], ['middle', 'Align middle', AlignCenterHorizontal], ['bottom', 'Align bottom', AlignEndHorizontal]];

function TextTools({ item, update }) {
  return <>
    {ACROSS.map(([align, title, icon]) =>
      <ToolbarButton key={align} icon={icon} title={title} active={(item.align || 'center') === align} onClick={() => update({ align })} />)}
    <Divider />
    {DOWN.map(([verticalAlign, title, icon]) =>
      <ToolbarButton key={verticalAlign} icon={icon} title={title} active={(item.verticalAlign || 'middle') === verticalAlign} onClick={() => update({ verticalAlign })} />)}
    <Divider />
    <ToolbarButton icon={Bold} active={item.weight >= 700} onClick={() => update({ weight: item.weight >= 700 ? 400 : 700 })} title="Bold" />
    <ToolbarButton icon={Italic} active={Boolean(item.italic)} onClick={() => update({ italic: !item.italic })} title="Italic" />
    <ToolbarButton
      icon={item.no_wrap ? ArrowRightToLine : WrapText}
      active={Boolean(item.no_wrap)}
      onClick={() => update({ no_wrap: !item.no_wrap })}
      title={item.no_wrap ? 'Wrap words' : 'Keep on one line'}
    />
    <ToolbarButton icon={BoxSelect} active={Boolean(item.fit_to_width)} onClick={() => update({ fit_to_width: !item.fit_to_width })} title="Fit the text to its box" />
    <Divider />
  </>;
}

/** Offer the most common changes below the selected elements, clear of the handle that turns them. */
export default function FloatingToolbar({ items, zoomScale, canvasWidth, canvasHeight }) {
  const { updateItem, deleteSelectedItems, duplicateSelected, groupSelected, ungroupSelected } = useStore.getState();

  const [item] = items;
  if (items.length === 1 && item.type === 'cut_line_indicator') return null;
  const single = items.length === 1 ? item : null;
  const isText = single?.type === 'text';

  const fill = () => {
    const filled = fillLabel(item, canvasWidth, canvasHeight);
    updateItem(item.id, isText ? { ...filled, align: 'center', verticalAlign: 'middle', fit_to_width: true } : filled);
  };

  const bounds = boundsOf(items);
  const middle = (bounds.x + bounds.width / 2 + WORKSPACE_PAD) * zoomScale;
  return (
    <div
      role="group"
      aria-label={single ? 'Selected object' : 'Selected objects'}
      className="absolute z-20 flex w-max max-w-[min(30rem,calc(100vw-2rem))] -translate-x-1/2 flex-wrap items-center justify-center gap-0.5 rounded-sm border border-neutral-300 bg-white p-1 shadow-md dark:border-neutral-700 dark:bg-neutral-800"
      style={{
        top: (bounds.y + bounds.height + WORKSPACE_PAD) * zoomScale + 14,
        // Stay within the page, or centred on it if that is narrower than the toolbar.
        left: `clamp(min(50%, 15rem), ${middle}px, max(50%, 100% - 15rem))`
      }}
      onMouseDown={(e) => e.stopPropagation()}
      onClick={(e) => e.stopPropagation()}
    >
      {isText && <TextTools item={item} update={(changes) => updateItem(item.id, changes)} />}
      {single && <ToolbarButton icon={Maximize} onClick={fill} title="Fill the whole label" />}
      {items.length > 1 && <ToolbarButton icon={Group} onClick={groupSelected} title="Group" />}
      {single?.type === 'group' && <ToolbarButton icon={Ungroup} onClick={ungroupSelected} title="Ungroup" />}
      <ToolbarButton icon={Copy} onClick={duplicateSelected} title="Duplicate (Ctrl+D)" />
      <ToolbarButton
        icon={Trash2}
        onClick={deleteSelectedItems}
        title="Delete"
        className="text-red-700 hover:bg-red-50 hover:text-red-800 dark:text-red-400 dark:hover:bg-red-900/30"
      />
    </div>
  );
}
