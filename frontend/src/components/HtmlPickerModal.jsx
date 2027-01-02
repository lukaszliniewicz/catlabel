import React, { useState } from 'react';
import Dialog, { Field } from './Dialog';
import { hintClass, inputClass, primaryButton, secondaryButton } from './styles';

const EXAMPLE = `<div style="display:flex; flex-direction:column; width:100%; height:100%; text-align:center;">
  <div style="flex:1; min-width:0; min-height:0; overflow:hidden;">
    <div class="auto-text">
      <h1>HELLO WORLD</h1>
    </div>
  </div>
  <div style="flex:1; min-width:0; min-height:0; overflow:hidden;">
    <div class="auto-text">
      <p>Custom HTML</p>
    </div>
  </div>
</div>`;

export default function HtmlPickerModal({ onClose, onSelect }) {
  const [content, setContent] = useState(EXAMPLE);
  return <Dialog title="Add custom HTML" width="max-w-2xl" onClose={onClose} onSubmit={() => onSelect(content)} footer={<>
    <button type="button" onClick={onClose} className={secondaryButton}>Cancel</button>
    <button type="submit" className={primaryButton}>Add to label</button>
  </>}>
    <div>
      <Field label="HTML with inline styles">
        <textarea value={content} onChange={event => setContent(event.target.value)} rows={12} spellCheck={false} className={`${inputClass} font-mono`} />
      </Field>
      <p className={hintClass}>Put text in an element with the class <code>auto-text</code> and leave out font sizes. Its size then follows the box around it.</p>
    </div>
  </Dialog>;
}
