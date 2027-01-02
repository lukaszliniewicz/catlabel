import React, { useEffect, useId, useRef, useState } from 'react';
import { Plus } from 'lucide-react';
import { useShallow } from 'zustand/react/shallow';
import { useStore } from '../../store';
import { fontName } from '../../domain/fonts';
import FileUploadButton from '../FileUploadButton';
import { hintClass, inputClass, labelClass } from '../styles';

/** Choose a font, or upload one and use it at once. */
export default function FontField({ label, name, value, onChange }) {
  const id = useId();
  const [message, setMessage] = useState('');
  const { fonts, uploadFont } = useStore(useShallow(state => ({ fonts: state.fonts, uploadFont: state.uploadFont })));
  // An upload that takes long must not undo a choice made since.
  const choices = useRef(0);
  useEffect(() => () => { choices.current += 1; }, []);
  const choose = font => { choices.current += 1; setMessage(''); onChange(font); };
  const upload = async event => {
    const file = event.target.files[0];
    if (!file) return;
    const choice = ++choices.current;
    setMessage(`Uploading ${file.name}…`);
    const font = await uploadFont(file);
    if (choice !== choices.current) return;
    setMessage(font ? `${fontName(font)} uploaded and chosen.` : '');
    if (font) onChange(font);
  };
  return <div>
    <label className={labelClass} htmlFor={id}>{label}</label>
    <div className="flex gap-2">
      <select id={id} name={name} value={value || 'RobotoCondensed.ttf'} onChange={event => choose(event.target.value)} className={inputClass}>
        <option value="arial.ttf">System Arial</option>
        {fonts.map(font => <option key={font.id} value={font.name}>{fontName(font.name)}</option>)}
      </select>
      <FileUploadButton label="Upload custom font" accept=".ttf,.otf" onChange={upload}
        className="flex min-h-11 min-w-11 items-center justify-center border border-neutral-300 bg-neutral-100 px-3 hover:bg-neutral-200 dark:border-neutral-700 dark:bg-neutral-800 dark:hover:bg-neutral-700"><Plus size={16} /></FileUploadButton>
    </div>
    <p role="status" className={message ? hintClass : ''}>{message}</p>
  </div>;
}
