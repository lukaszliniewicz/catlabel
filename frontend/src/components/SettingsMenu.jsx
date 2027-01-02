import React, { useEffect, useState } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { Settings } from 'lucide-react';
import { useStore } from '../store';
import { apiJson } from '../utils/apiClient';
import { CTRL } from '../utils/canvasShortcuts';
import { usePopover } from '../utils/usePopover';
import DefaultsDialog from './DefaultsDialog';
import Dialog from './Dialog';
import QuitDialog from './QuitDialog';

const THEMES = [['auto', 'Like the system'], ['light', 'Light'], ['dark', 'Dark']];
const SHORTCUTS = [
  [`${CTRL}S`, 'Save'],
  [`${CTRL}P`, 'Open the print panel'],
  [`${CTRL}Z, ${CTRL}Y`, 'Undo, redo'],
  [`${CTRL}C, ${CTRL}X, ${CTRL}V`, 'Copy, cut, paste'],
  [`${CTRL}D`, 'Duplicate'],
  [`${CTRL}A`, 'Select everything on the label'],
  ['Shift and click', 'Select several elements'],
  ['Arrow keys', 'Move by one dot, with Shift by ten'],
  ['Delete', 'Delete the selection'],
  ['Right click', 'More actions'],
  ['Escape', 'Deselect'],
  [`${CTRL}scroll`, 'Zoom'],
  ['Space and drag', 'Move around']
];

function ShortcutsDialog({ onClose }) {
  return <Dialog title="Keyboard shortcuts" onClose={onClose}>
    <table className="w-full text-left text-sm">
      <tbody>{SHORTCUTS.map(([keys, effect]) => <tr key={keys} className="border-t border-neutral-200 first:border-t-0 dark:border-neutral-800">
        <th scope="row" className="py-2 pr-4 font-medium">{keys}</th><td className="py-2">{effect}</td>
      </tr>)}</tbody>
    </table>
  </Dialog>;
}

/** What belongs to the app and not to the open design. */
export default function SettingsMenu({ onOpenHarness }) {
  const { ref, isOpen, setIsOpen, close } = usePopover();
  const [dialog, setDialog] = useState(null);
  const { theme, setTheme, setShowAiConfig } = useStore(useShallow(state => ({
    theme: state.theme, setTheme: state.setTheme, setShowAiConfig: state.setShowAiConfig
  })));
  const [canQuit, setCanQuit] = useState(false);
  useEffect(() => {
    if (!isOpen) return;
    // A server that other programs or computers use is not for this page to stop.
    apiJson('/api/quit').then(({ available }) => setCanQuit(available === true), () => setCanQuit(false));
  }, [isOpen]);
  // A dialog gives the focus back to what had it before, and that cannot be an entry that is gone.
  const open = action => () => { close(); action(); };
  const entry = 'block min-h-11 w-full px-4 text-left text-sm hover:bg-neutral-100 dark:hover:bg-neutral-800';
  return <div ref={ref} className="relative">
    <button type="button" aria-expanded={isOpen} onClick={() => setIsOpen(!isOpen)} className="flex min-h-11 items-center gap-2 px-2 text-sm hover:bg-neutral-100 dark:hover:bg-neutral-800">
      <Settings size={18} aria-hidden="true" /><span className="max-xl:sr-only">Settings</span>
    </button>
    {isOpen && <div className="absolute right-0 top-full z-30 mt-2 w-64 border border-neutral-300 bg-white py-2 shadow-xl dark:border-neutral-700 dark:bg-neutral-900">
      <fieldset className="border-b border-neutral-200 px-4 pb-2 dark:border-neutral-800">
        <legend className="float-left w-full py-2 text-sm font-semibold">Appearance</legend>
        {THEMES.map(([value, label]) => <label key={value} className="flex min-h-9 w-full cursor-pointer items-center gap-3 text-sm">
          <input type="radio" name="theme" checked={theme === value} onChange={() => setTheme(value)} className="size-4 accent-blue-700" />{label}
        </label>)}
      </fieldset>
      <button type="button" onClick={open(() => setDialog('defaults'))} className={`${entry} mt-2`}>Defaults</button>
      <button type="button" onClick={open(() => setShowAiConfig(true))} className={entry}>AI settings</button>
      <button type="button" onClick={open(onOpenHarness)} className={entry}>Connect AI harness</button>
      <button type="button" onClick={open(() => setDialog('shortcuts'))} className={entry}>Keyboard shortcuts</button>
      {canQuit && <button type="button" onClick={open(() => setDialog('quit'))} className={`${entry} mt-2 border-t border-neutral-200 dark:border-neutral-800`}>Quit CatLabel</button>}
    </div>}
    {dialog === 'shortcuts' && <ShortcutsDialog onClose={() => setDialog(null)} />}
    {dialog === 'quit' && <QuitDialog onClose={() => setDialog(null)} />}
    {dialog === 'defaults' && <DefaultsDialog onClose={() => setDialog(null)} />}
  </div>;
}
