import React from 'react';
import {
  AlignCenterHorizontal, AlignCenterVertical, AlignEndHorizontal, AlignEndVertical,
  AlignHorizontalSpaceBetween, AlignStartHorizontal, AlignStartVertical, AlignVerticalSpaceBetween
} from 'lucide-react';
import { useStore } from '../../store';
import { headingClass, labelClass, secondaryButton } from '../styles';

const ALIGN = [
  ['left', 'Left', AlignStartVertical], ['centre', 'Centre', AlignCenterVertical], ['right', 'Right', AlignEndVertical],
  ['top', 'Top', AlignStartHorizontal], ['middle', 'Middle', AlignCenterHorizontal], ['bottom', 'Bottom', AlignEndHorizontal]
];
const SPACE = [
  ['across', 'Across', AlignHorizontalSpaceBetween], ['down', 'Down', AlignVerticalSpaceBetween]
];

/** Arrange several elements at once. */
export default function SelectionSettings({ count }) {
  const { arrangeSelected, duplicateSelected, groupSelected, deleteSelectedItems } = useStore.getState();
  const buttons = actions => actions.map(([how, label, Icon]) =>
    <button key={how} type="button" disabled={actions === SPACE && count < 3} onClick={() => arrangeSelected(how)}
      className={`${secondaryButton} flex items-center gap-2 px-3 text-left`}>
      <Icon size={16} aria-hidden="true" className="shrink-0" />{label}
    </button>);
  return <section aria-label="Selected objects" className="space-y-5">
    <h2 className={headingClass}>{count} objects selected</h2>
    <div role="group" aria-label="Line up">
      <p className={labelClass}>Line up</p>
      <div className="grid grid-cols-3 gap-2">{buttons(ALIGN)}</div>
    </div>
    <div role="group" aria-label="Space evenly">
      <p className={labelClass}>Space evenly{count < 3 && ' (three objects or more)'}</p>
      <div className="grid grid-cols-3 gap-2">{buttons(SPACE)}</div>
    </div>
    <div className="flex flex-wrap gap-2">
      <button type="button" className={secondaryButton} onClick={groupSelected}>Group</button>
      <button type="button" className={secondaryButton} onClick={duplicateSelected}>Duplicate</button>
      <button type="button" onClick={deleteSelectedItems}
        className={`${secondaryButton} border-red-300 text-red-700 dark:border-red-800 dark:text-red-400`}>Delete all {count}</button>
    </div>
  </section>;
}
