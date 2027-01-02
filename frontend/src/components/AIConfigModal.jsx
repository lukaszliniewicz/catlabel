import React, { useEffect, useState } from 'react';
import { Trash2 } from 'lucide-react';
import { apiFetch, apiJson } from '../utils/apiClient';
import { newId } from '../utils/newId';
import ConfirmActionDialog from './ConfirmActionDialog';
import Dialog, { Field } from './Dialog';
import { headingClass, hintClass, inputClass, labelClass, primaryButton, secondaryButton } from './styles';

const PROVIDER_TYPES = { openai: 'OpenAI', gemini: 'Google Gemini', vertex_ai: 'Google Vertex AI', custom: 'Other (OpenAI compatible)' };
// What was not saved yet has an id for the editor only.
const isNew = ({ id }) => String(id).startsWith('new-');
const withoutNewId = ({ id, ...entry }) => isNew({ id }) ? entry : { id, ...entry };
const checkClass = 'flex min-h-11 cursor-pointer items-center gap-3 text-sm';
const boxClass = 'size-4 accent-blue-700';

function loadProviders(signal) {
  return apiJson('/api/ai/config', { signal }, {
    validate: (value) => Array.isArray(value) && value.every((provider) => (
      provider && typeof provider === 'object' && Array.isArray(provider.models)
    )),
    validationMessage: 'AI provider data is malformed.'
  });
}

/** A key goes only to the server it was typed for. */
const needsKeyAgain = (provider, saved) => Boolean(saved?.has_api_key) && !provider.api_key && !provider.clear_api_key
  && (provider.provider !== saved.provider || provider.base_url.trim() !== saved.base_url);

function describeKey(provider, saved) {
  if (provider.clear_api_key) return 'The saved credentials will be removed when you save.';
  if (needsKeyAgain(provider, saved)) return 'The type or base URL has changed. Enter the key again, or remove the saved one below.';
  if (provider.has_api_key) return 'Credentials are saved on the server and are never sent back to this browser. Enter a replacement to change them.';
  return provider.provider === 'custom' ? 'No key saved. Most local servers need none.'
    : 'No credentials saved. You can enter them above or use server environment variables.';
}

const withoutTypedKey = (provider, hasKey = provider.has_api_key) => (
  { ...provider, api_key: '', clear_api_key: false, has_api_key: hasKey }
);

function DeleteButton({ name, onClick }) {
  return <button type="button" aria-label={`Delete ${name}`} title="Delete" onClick={onClick}
    className="grid size-11 shrink-0 place-items-center text-neutral-600 hover:text-red-700 dark:text-neutral-400 dark:hover:text-red-400"><Trash2 size={16} /></button>;
}

function ProviderFields({ provider, saved, update }) {
  const change = name => event => update({ [name]: event.target.value });
  const isVertex = provider.provider === 'vertex_ai', isCustom = provider.provider === 'custom';
  const secret = {
    id: 'provider-secret', 'aria-describedby': 'provider-secret-status', value: provider.api_key, className: inputClass,
    onChange: event => update({ api_key: event.target.value, ...(event.target.value ? { clear_api_key: false } : {}) }),
    placeholder: provider.has_api_key ? 'Saved. Leave blank to keep it.' : isVertex ? '{"type": "service_account", ...}' : 'Enter a key'
  };
  return <div className="space-y-4">
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label="Name"><input type="text" value={provider.name} onChange={change('name')} className={inputClass} /></Field>
      <Field label="Type">
        <select value={provider.provider} onChange={change('provider')} className={inputClass}>
          {Object.entries(PROVIDER_TYPES).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
        </select>
      </Field>
    </div>
    {(isCustom || provider.base_url) && <div>
      <Field label="Base URL"><input type="url" value={provider.base_url} onChange={change('base_url')} className={inputClass} placeholder="http://localhost:1234/v1" /></Field>
      <p className={hintClass}>Your labels and messages go to this address. {isCustom ? 'It is the one that LM Studio, Ollama or another OpenAI-compatible server shows.' : 'Leave it empty to use the provider’s own.'}</p>
    </div>}
    {isVertex && <Field label="Region"><input type="text" value={provider.vertex_region || ''} onChange={change('vertex_region')} className={inputClass} placeholder="us-central1" /></Field>}
    <div>
      {!provider.use_env && <>
        <label htmlFor="provider-secret" className={labelClass}>{isVertex ? 'Service account JSON' : 'API key'}</label>
        {isVertex ? <textarea rows={3} {...secret} /> : <input type="password" autoComplete="new-password" {...secret} />}
      </>}
      <p id="provider-secret-status" className={hintClass}>{describeKey(provider, saved)}</p>
      <label className={checkClass}>
        <input type="checkbox" checked={provider.use_env} onChange={event => update({ use_env: event.target.checked })} className={boxClass} />
        Take the key from the server’s environment variables
      </label>
      {provider.has_api_key && <label className={checkClass}>
        <input type="checkbox" checked={provider.clear_api_key} onChange={event => update({ clear_api_key: event.target.checked, ...(event.target.checked ? { api_key: '' } : {}) })} className={boxClass} />
        Remove the saved key
      </label>}
    </div>
  </div>;
}

function ModelFields({ model, isCustom, update, onUse, onDelete }) {
  return <li className="space-y-3 border-t border-neutral-200 py-4 dark:border-neutral-800">
    <div className="flex items-center justify-between gap-3">
      <label className={`${checkClass} ${model.is_active ? 'font-semibold' : ''}`}>
        <input type="radio" name="active-model" checked={model.is_active} onChange={onUse} className={boxClass} />
        {model.is_active ? 'In use' : 'Use this model'}
      </label>
      <DeleteButton name={model.name} onClick={onDelete} />
    </div>
    <div className="grid gap-4 sm:grid-cols-2">
      <div>
        <Field label="Model ID"><input value={model.model_name} onChange={event => update({ model_name: event.target.value })} className={inputClass} placeholder="gpt-4o" /></Field>
        {isCustom && <p className={hintClass}>Exactly as the server lists it.</p>}
      </div>
      <Field label="Shown as"><input value={model.name} onChange={event => update({ name: event.target.value })} className={inputClass} /></Field>
      <Field label="Reasoning">
        <select value={model.reasoning_effort || ''} onChange={event => update({ reasoning_effort: event.target.value })} className={inputClass}>
          <option value="">As the model likes</option>
          <option value="low">Low</option>
          <option value="medium">Medium</option>
          <option value="high">High</option>
        </select>
      </Field>
      <label className={`${checkClass} self-end`}>
        <input type="checkbox" checked={model.vision_capable} onChange={event => update({ vision_capable: event.target.checked })} className={boxClass} />
        Can see pictures
      </label>
    </div>
  </li>;
}

/** Choose whose model the assistant uses, and store the keys on the server. */
export default function AIConfigModal({ onClose }) {
  const [saved, setSaved] = useState([]);
  const [providers, setProviders] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [isSaving, setIsSaving] = useState(false);
  const [isDiscarding, setIsDiscarding] = useState(false);
  const [deletion, setDeletion] = useState(null);
  const [error, setError] = useState('');
  const current = providers.find(({ id }) => id === selectedId);

  useEffect(() => {
    const controller = new AbortController();
    loadProviders(controller.signal).then(data => {
      const loaded = data.map(provider => withoutTypedKey(provider));
      setSaved(loaded);
      setProviders(loaded);
      const active = data.findLast(provider => provider.models.some(model => model.is_active));
      setSelectedId(active?.id ?? data[0]?.id ?? null);
    }).catch(problem => { if (!controller.signal.aborted) setError(problem.message || 'The AI settings could not be loaded.'); });
    return () => controller.abort();
  }, []);

  const requestClose = () => {
    const isSaved = provider => JSON.stringify(provider) === JSON.stringify(saved.find(({ id }) => id === provider.id));
    if (providers.every(isSaved)) onClose();
    else setIsDiscarding(true);
  };
  const update = patch => setProviders(all => all.map(provider => provider.id === selectedId ? { ...provider, ...patch } : provider));
  const updateModel = (id, patch) => update({ models: current.models.map(model => model.id === id ? { ...model, ...patch } : model) });
  // One model is in use among those of all providers.
  const chooseModel = id => setProviders(all => all.map(provider => ({ ...provider, models: provider.models.map(model => ({ ...model, is_active: model.id === id })) })));
  const isNoneInUse = !providers.some(({ models }) => models.some(model => model.is_active));
  const addProvider = () => {
    const provider = {
      id: `new-${newId()}`, name: 'New provider', provider: 'openai', api_key: '', has_api_key: false, clear_api_key: false, base_url: '', use_env: false, vertex_region: '',
      models: [{ id: `new-${newId()}`, name: 'GPT-4o', model_name: 'gpt-4o', vision_capable: true, reasoning_effort: '', is_active: isNoneInUse }]
    };
    setProviders([...providers, provider]);
    setSelectedId(provider.id);
  };
  const addModel = () => update({ models: [...current.models, { id: `new-${newId()}`, name: 'New model', model_name: '', vision_capable: false, reasoning_effort: '', is_active: isNoneInUse }] });
  const removeProvider = ({ id }) => {
    const rest = providers.filter(provider => provider.id !== id);
    setSaved(all => all.filter(provider => provider.id !== id));
    setProviders(rest);
    if (selectedId === id) setSelectedId(rest[0]?.id ?? null);
  };
  const confirmDeletion = async () => {
    const { provider } = deletion;
    setDeletion({ provider, busy: true });
    try {
      await apiFetch(`/api/ai/config/${provider.id}`, { method: 'DELETE' });
      removeProvider(provider);
      setDeletion(null);
    } catch (problem) {
      setDeletion({ provider, error: problem.message || 'The provider could not be deleted.' });
    }
  };

  const save = async () => {
    setIsSaving(true);
    setError('');
    for (const provider of providers) {
      try {
        const { id } = await apiJson('/api/ai/config', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ...withoutNewId(provider), models: provider.models.map(withoutNewId) })
        });
        // If a later provider fails, trying again must not add this one twice.
        const stored = withoutTypedKey({ ...provider, id }, Boolean(provider.api_key) || (provider.has_api_key && !provider.clear_api_key));
        setProviders(all => all.map(entry => entry.id === provider.id ? stored : entry));
        setSaved(all => [...all.filter(entry => entry.id !== id), stored]);
        setSelectedId(selected => selected === provider.id ? id : selected);
      } catch (problem) {
        setError(problem.message || `${provider.name} could not be saved.`);
        setSelectedId(provider.id);
        setIsSaving(false);
        return;
      }
    }
    onClose();
  };

  return <Dialog title="AI settings" width="max-w-3xl" isBusy={isSaving} onClose={requestClose} footer={<>
    <button type="button" disabled={isSaving} onClick={requestClose} className={secondaryButton}>Cancel</button>
    <button type="button" disabled={isSaving || !current} onClick={save} className={primaryButton}>{isSaving ? 'Saving…' : 'Save'}</button>
  </>}>
    {error && <p role="alert" className="border-l-2 border-red-500 pl-3 text-sm">{error}</p>}
    {/* What is typed while saving would be lost when the window closes. */}
    <fieldset disabled={isSaving} className="min-w-0 gap-8 max-sm:space-y-6 sm:flex">
      <section aria-label="Providers" className="shrink-0 sm:w-52">
        <h3 className={headingClass}>Providers</h3>
        <ul className="my-2">
          {providers.map(provider => <li key={provider.id} className={`flex items-center ${provider.id === selectedId ? 'bg-blue-50 dark:bg-blue-950' : 'hover:bg-neutral-100 dark:hover:bg-neutral-800'}`}>
            <button type="button" aria-current={provider.id === selectedId || undefined} onClick={() => setSelectedId(provider.id)}
              className={`min-h-11 min-w-0 flex-1 truncate px-3 text-left text-sm ${provider.id === selectedId ? 'font-semibold' : ''}`}>{provider.name}</button>
            <DeleteButton name={provider.name} onClick={() => isNew(provider) ? removeProvider(provider) : setDeletion({ provider })} />
          </li>)}
        </ul>
        <button type="button" onClick={addProvider} className={`${secondaryButton} w-full`}>Add provider</button>
      </section>
      {current ? <div className="min-w-0 flex-1 space-y-6">
        <ProviderFields key={current.id} provider={current} saved={saved.find(({ id }) => id === current.id)} update={update} />
        <section>
          <div className="mb-2 flex items-center justify-between gap-3">
            <h3 className={headingClass}>Models</h3>
            <button type="button" onClick={addModel} className={secondaryButton}>Add model</button>
          </div>
          <ul>{current.models.map(model => <ModelFields key={model.id} model={model} isCustom={current.provider === 'custom'} update={patch => updateModel(model.id, patch)}
            onUse={() => chooseModel(model.id)} onDelete={() => update({ models: current.models.filter(({ id }) => id !== model.id) })} />)}</ul>
          {current.models.length === 0 && <p className={hintClass}>Add the model that the assistant should use.</p>}
        </section>
      </div> : <p className="flex-1 text-sm text-neutral-700 dark:text-neutral-300">Add the provider whose model the assistant should use. A server on your own computer, such as LM Studio or Ollama, works too.</p>}
    </fieldset>
    {isDiscarding && <ConfirmActionDialog title="Close without saving?" message="Your changes to the AI settings, including any keys you typed, will be lost."
      actionLabel="Discard changes" cancelLabel="Keep editing" onClose={() => setIsDiscarding(false)} onConfirm={onClose} />}
    {deletion && <ConfirmActionDialog title={`Delete ${deletion.provider.name}?`} message="Its models and its saved key are deleted at once." actionLabel="Delete provider"
      busy={deletion.busy} error={deletion.error} onClose={() => setDeletion(null)} onConfirm={confirmDeletion} />}
  </Dialog>;
}
