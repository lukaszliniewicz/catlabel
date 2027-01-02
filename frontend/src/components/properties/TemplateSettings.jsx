import React, { lazy, useId, useState } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { TEMPLATE_METADATA, templateFields } from '../../domain/templates';
import { useStore } from '../../store';
import { getPageLayout } from '../../utils/canvasPages';
import { formatHtml } from '../../utils/formatHtml';
import { Field } from '../Dialog';
import LazyFeature from '../LazyFeature';
import SettingsSection from '../SettingsSection';
import { hintClass, inputClass, labelClass, secondaryButton } from '../styles';

const IconPicker = lazy(() => import('../IconPicker'));

function TemplateField({ field: { label, type, options }, value, onChange, onPickIcon }) {
  if (type === 'boolean') {
    return <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm">
      <input type="checkbox" checked={value === true || value === 'true'} onChange={event => onChange(event.target.checked)} className="size-4 accent-blue-700" />{label}
    </label>;
  }
  if (type === 'icon') {
    return <div role="group" aria-label={label}>
      <p className={labelClass}>{label}</p>
      <div className="flex items-center gap-3">
        {value && <img src={value} alt="Chosen icon" className="size-11 border border-neutral-300 bg-white object-contain p-1 dark:border-neutral-700" />}
        <button type="button" onClick={onPickIcon} className={secondaryButton}>Choose icon</button>
      </div>
    </div>;
  }
  const input = { value, onChange: event => onChange(event.target.value), className: inputClass };
  return <Field label={label}>
    {type === 'textarea' ? <textarea rows={3} {...input} />
      : type === 'select' ? <select {...input}>{(options || []).map(option => <option key={option.value || option} value={option.value || option}>{option.label || option}</option>)}</select>
        : <input type="text" {...input} />}
  </Field>;
}

/** The texts and choices of the template on the label in view. */
export function TemplateFields() {
  const template = useStore(state => getPageLayout(state, state.currentPage)?.activeTemplate);
  const { page, session, updateTemplateParams } = useStore(useShallow(state => ({
    page: state.currentPage, session: state.documentSessionId, updateTemplateParams: state.updateTemplateParams
  })));
  const [iconField, setIconField] = useState(null);
  const metadata = template && TEMPLATE_METADATA.find(({ id }) => id === template.id);
  if (!metadata) return null;
  // The picker belongs to the label that was in view when it was opened.
  const owner = `${session}-${page}-${template.id}`;
  return <SettingsSection title={metadata.name}>
    {templateFields(metadata, template.params).map(field => <TemplateField key={field.name} field={field} value={template.params[field.name] ?? field.default ?? ''}
      onChange={value => updateTemplateParams({ [field.name]: value })} onPickIcon={() => setIconField({ name: field.name, owner })} />)}
    {iconField?.owner === owner && <LazyFeature label="icon picker" onClose={() => setIconField(null)}>
      <IconPicker onClose={() => setIconField(null)} onSelect={icon => { updateTemplateParams({ [iconField.name]: icon }); setIconField(null); }} />
    </LazyFeature>}
  </SettingsSection>;
}

/** The HTML that lies under the objects of a label. */
export function BackgroundHtml() {
  const id = useId();
  const { page, html, isTemplate } = useStore(useShallow(state => {
    const layout = getPageLayout(state, state.currentPage);
    return { page: state.currentPage, html: layout?.htmlContent || '', isTemplate: Boolean(layout?.activeTemplate) };
  }));
  const { setHtmlContent, ejectTemplate } = useStore.getState();
  const format = () => formatHtml(html, state => state.currentPage === page ? getPageLayout(state, page)?.htmlContent : null, setHtmlContent);
  return <div>
    <div className="flex items-center justify-between gap-3">
      <label htmlFor={id} className={labelClass}>Background HTML</label>
      {isTemplate ? <button type="button" onClick={ejectTemplate} className="min-h-11 text-sm font-medium underline underline-offset-2">Edit as HTML</button>
        : html && <button type="button" onClick={format} className="min-h-11 text-sm font-medium underline underline-offset-2">Tidy up</button>}
    </div>
    <textarea id={id} value={html} readOnly={isTemplate} rows={8} spellCheck={false} onChange={event => setHtmlContent(event.target.value)}
      placeholder="<div class='auto-text'>Hello world</div>" className={`${inputClass} font-mono read-only:bg-neutral-100 dark:read-only:bg-neutral-900`} />
    <p className={hintClass}>{isTemplate ? 'The template writes this. As HTML you can change everything, but its fields are gone.'
      : <>Text in an element with the class <code>auto-text</code> fills the box around it.</>}</p>
  </div>;
}
