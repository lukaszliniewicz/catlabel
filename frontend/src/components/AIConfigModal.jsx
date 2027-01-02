import React, { useCallback, useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { X, Save, Plus, Trash, Eye, CheckCircle2, Circle, Settings2 } from 'lucide-react';
import { apiFetch, apiJson } from '../utils/apiClient';
import { useDialogAccessibility } from '../utils/useDialogAccessibility';
import ConfirmActionDialog from './ConfirmActionDialog';
import { Field } from './Dialog';
import { hintClass, inputClass, labelClass } from './styles';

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

export default function AIConfigModal({ onClose }) {
  const [saved, setSaved] = useState([]);
  const [isDiscarding, setIsDiscarding] = useState(false);
  const [providers, setProviders] = useState([]);
  const [selectedProviderId, setSelectedProviderId] = useState(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const requestClose = () => {
    if (saving) return;
    const isSaved = provider => JSON.stringify(provider) === JSON.stringify(saved.find(({ id }) => id === provider.id));
    if (providers.every(isSaved)) onClose();
    else setIsDiscarding(true);
  };
  const dialogRef = useDialogAccessibility(requestClose);

  const applyProviders = useCallback((data) => {
    const loaded = data.map((provider) => withoutTypedKey(provider));
    setSaved(loaded);
    setProviders(loaded);
    const activeProvider = data.findLast((provider) => provider.models.some((model) => model.is_active));
    setSelectedProviderId(activeProvider?.id ?? data[0]?.id ?? null);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    loadProviders(controller.signal)
      .then((data) => { if (active) applyProviders(data); })
      .catch((error) => {
        if (active) {
          console.error('Failed to load AI providers', error);
          setError(error.message || 'Failed to load AI providers.');
        }
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [applyProviders]);

  const handleAddProvider = () => {
    const timestamp = Date.now();
    const newProvider = {
      id: `new-prov-${timestamp}`,
      name: 'New provider',
      provider: 'openai',
      api_key: '',
      has_api_key: false,
      clear_api_key: false,
      base_url: '',
      use_env: false,
      vertex_region: '',
      models: [
        {
          id: `new-mod-${timestamp}`,
          name: 'GPT-4o',
          model_name: 'gpt-4o',
          vision_capable: true,
          reasoning_effort: '',
          is_active: false
        }
      ]
    };
    setProviders([...providers, newProvider]);
    setSelectedProviderId(newProvider.id);
  };

  const handleUpdateProvider = (field, value) => {
    setProviders(providers.map((provider) => (
      provider.id === selectedProviderId ? {
        ...provider,
        [field]: value,
        ...(field === 'api_key' && value ? { clear_api_key: false } : {}),
        ...(field === 'clear_api_key' && value ? { api_key: '' } : {})
      } : provider
    )));
  };

  const handleUpdateModel = (modelId, field, value) => {
    setProviders(providers.map((provider) => {
      if (field === 'is_active' && value === true) {
        return {
          ...provider,
          models: provider.models.map((model) => ({
            ...model,
            is_active: model.id === modelId
          }))
        };
      }

      if (provider.id !== selectedProviderId) {
        return provider;
      }

      return {
        ...provider,
        models: provider.models.map((model) => (
          model.id === modelId ? { ...model, [field]: value } : model
        ))
      };
    }));
  };

  const handleAddModel = () => {
    setProviders(providers.map((provider) => {
      if (provider.id !== selectedProviderId) {
        return provider;
      }

      return {
        ...provider,
        models: [
          ...provider.models,
          {
            id: `new-mod-${Date.now()}`,
            name: 'New model',
            model_name: '',
            vision_capable: false,
            reasoning_effort: '',
            is_active: false
          }
        ]
      };
    }));
  };

  const handleDeleteModel = (modelId) => {
    setProviders(providers.map((provider) => {
      if (provider.id !== selectedProviderId) {
        return provider;
      }

      return {
        ...provider,
        models: provider.models.filter((model) => model.id !== modelId)
      };
    }));
  };

  const handleDeleteProvider = async (id) => {
    if (String(id).startsWith('new-')) {
      const nextProviders = providers.filter((provider) => provider.id !== id);
      setProviders(nextProviders);
      if (selectedProviderId === id) {
        setSelectedProviderId(nextProviders[0]?.id || null);
      }
      return;
    }

    if (confirm("Delete this provider and all its models?")) {
      try {
        await apiFetch(`/api/ai/config/${id}`, { method: 'DELETE' });
        setSaved((current) => current.filter((provider) => provider.id !== id));
        const nextProviders = providers.filter((provider) => provider.id !== id);
        setProviders(nextProviders);
        if (selectedProviderId === id) setSelectedProviderId(nextProviders[0]?.id || null);
      } catch (deleteError) {
        setError(deleteError.message || 'Failed to delete the AI provider.');
      }
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setError('');
    let saved = true;

    for (const provider of providers) {
      const payload = { ...provider };
      if (String(provider.id).startsWith('new-')) {
        delete payload.id;
      }

      payload.models = provider.models.map((model) => {
        const modelPayload = { ...model };
        if (String(model.id).startsWith('new-')) {
          delete modelPayload.id;
        }
        return modelPayload;
      });

      try {
        const { id } = await apiJson('/api/ai/config', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });
        // If a later provider fails, trying again must not add this one twice.
        const stored = withoutTypedKey({ ...provider, id }, Boolean(provider.api_key) || (provider.has_api_key && !provider.clear_api_key));
        setProviders((current) => current.map((entry) => (entry.id === provider.id ? stored : entry)));
        setSaved((current) => [...current.filter((entry) => entry.id !== id), stored]);
        setSelectedProviderId((current) => (current === provider.id ? id : current));
      } catch (e) {
        console.error("Failed to save provider", provider.name, e);
        setError(e.message || `Failed to save ${provider.name}.`);
        setSelectedProviderId(provider.id);
        saved = false;
        break;
      }
    }

    setSaving(false);
    if (saved) onClose();
  };

  const current = providers.find((provider) => provider.id === selectedProviderId);
  const savedCurrent = saved.find((provider) => provider.id === selectedProviderId);

  const modalContent = (
    <div className="fixed inset-0 bg-black/50 z-60 flex items-center justify-center p-4 backdrop-blur-xs">
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-label="AI provider settings" tabIndex={-1} className="bg-white dark:bg-neutral-950 w-full max-w-4xl rounded-xl shadow-2xl border border-neutral-200 dark:border-neutral-800 h-[85vh] max-h-[700px] overflow-hidden">
        {/* What is typed while saving would be lost when the window closes. */}
        <fieldset disabled={saving} className="flex h-full min-w-0">
        <div className="w-1/3 border-r border-neutral-100 dark:border-neutral-800 flex flex-col bg-neutral-50 dark:bg-neutral-900/50">
          <div className="p-4 border-b border-neutral-100 dark:border-neutral-800 flex items-center justify-between">
            <h3 className="font-serif text-base dark:text-white">AI providers</h3>
            <button type="button" aria-label="Add provider" onClick={handleAddProvider} className="text-blue-500 hover:text-blue-600 bg-blue-50 dark:bg-blue-900/20 p-1.5 rounded-sm">
              <Plus size={16} />
            </button>
          </div>
          <div className="flex-1 overflow-y-auto p-3 space-y-2">
            {providers.map((provider) => (
              <div
                key={provider.id}
                className={`rounded-lg flex items-center transition-colors ${selectedProviderId === provider.id ? 'bg-white dark:bg-neutral-800 shadow-sm border border-neutral-200 dark:border-neutral-700' : 'hover:bg-neutral-100 dark:hover:bg-neutral-800 border border-transparent'}`}
              >
                <button type="button" onClick={() => setSelectedProviderId(provider.id)} className="min-w-0 flex-1 p-3 text-left">
                  <div className="text-sm font-bold dark:text-white">{provider.name}</div>
                  <div className="text-xs text-neutral-500 mt-1 flex gap-2">
                    <span>{provider.provider}</span>
                    <span className="text-blue-500">{provider.models.length === 1 ? '1 model' : `${provider.models.length} models`}</span>
                  </div>
                </button>
                <button type="button" aria-label={`Delete ${provider.name}`} onClick={() => handleDeleteProvider(provider.id)} className="mr-2 p-2 text-neutral-400 hover:text-red-500">
                  <Trash size={14} />
                </button>
              </div>
            ))}
            {providers.length === 0 && <div className="text-xs text-neutral-400 text-center mt-4">No providers configured</div>}
          </div>
        </div>

        <div className="w-2/3 flex flex-col bg-white dark:bg-neutral-950 relative">
          <div className="flex items-center justify-between p-4 border-b border-neutral-100 dark:border-neutral-800 shrink-0">
            <h3 className="font-serif text-lg dark:text-white flex items-center gap-2">
              <Settings2 size={18} className="text-blue-500" />
              Configure provider
            </h3>
            <button onClick={requestClose} aria-label="Close AI settings" className="p-2 text-neutral-500 hover:text-neutral-900 dark:hover:text-white transition-colors">
              <X size={20} />
            </button>
          </div>

          {error && <div role="alert" className="border-b border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700 dark:border-red-900 dark:bg-red-950 dark:text-red-300">{error}</div>}

          {current ? (
            <div className="p-6 overflow-y-auto flex-1">
              <div className="bg-neutral-50 dark:bg-neutral-900/30 p-4 rounded-lg border border-neutral-200 dark:border-neutral-800 mb-8">
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <Field label="Provider alias">
                      <input type="text" value={current.name} onChange={(e) => handleUpdateProvider('name', e.target.value)} className={inputClass} placeholder="e.g. OpenAI Corporate" />
                    </Field>
                  </div>
                  <div>
                    <Field label="Provider type">
                      <select value={current.provider} onChange={(e) => handleUpdateProvider('provider', e.target.value)} className={inputClass}>
                      <option value="openai">OpenAI</option>
                      <option value="gemini">Google Gemini</option>
                      <option value="vertex_ai">Google Vertex AI</option>
                      <option value="custom">Custom (OpenAI compatible)</option>
                    </select>
                    </Field>
                  </div>
                </div>

                <div className="mt-4">
                  <label className="flex items-center gap-2 text-xs font-medium text-neutral-600 dark:text-neutral-400 cursor-pointer mb-2">
                    <input type="checkbox" checked={current.use_env} onChange={(e) => handleUpdateProvider('use_env', e.target.checked)} />
                    Use the server's environment variables instead of the key below
                  </label>

                  {!current.use_env && (
                    <>
                      <label htmlFor="provider-secret" className={`${labelClass} mt-3`}>{current.provider === 'vertex_ai' ? 'Service account JSON' : 'API key'}</label>
                      {current.provider === 'vertex_ai' ? (
                        <textarea id="provider-secret" aria-describedby="provider-secret-status" value={current.api_key} onChange={(e) => handleUpdateProvider('api_key', e.target.value)} className={inputClass} rows={3} placeholder={current.has_api_key ? 'Credentials saved. Leave blank to keep them.' : '{"type": "service_account", ...}'} />
                      ) : (
                        <input id="provider-secret" aria-describedby="provider-secret-status" type="password" autoComplete="new-password" value={current.api_key} onChange={(e) => handleUpdateProvider('api_key', e.target.value)} className={inputClass} placeholder={current.has_api_key ? 'Key saved. Leave blank to keep it.' : 'Enter an API key'} />
                      )}
                    </>
                  )}
                  <p id="provider-secret-status" className="mt-2 text-xs text-neutral-600 dark:text-neutral-400">
                    {describeKey(current, savedCurrent)}
                  </p>
                  {current.has_api_key && (
                    <label className="mt-2 flex items-center gap-2 text-xs text-neutral-700 dark:text-neutral-300">
                      <input type="checkbox" checked={current.clear_api_key} onChange={(e) => handleUpdateProvider('clear_api_key', e.target.checked)} />
                      Remove saved credentials when saving
                    </label>
                  )}
                </div>

                {(current.provider === 'custom' || current.base_url) && (
                  <div className="mt-4">
                    <Field label="Base URL">
                      <input type="url" value={current.base_url} onChange={(e) => handleUpdateProvider('base_url', e.target.value)} className={inputClass} placeholder="http://localhost:1234/v1" />
                    </Field>
                    <p className={hintClass}>Your labels and messages go to this address. {current.provider === 'custom' ? 'It is the one that LM Studio, Ollama or another OpenAI-compatible server shows.' : 'Leave it empty to use the provider’s own.'}</p>
                  </div>
                )}

                {current.provider === 'vertex_ai' && (
                  <div className="mt-4">
                    <Field label="Vertex region">
                      <input type="text" value={current.vertex_region || ''} onChange={(e) => handleUpdateProvider('vertex_region', e.target.value)} className={inputClass} placeholder="e.g. us-central1" />
                    </Field>
                  </div>
                )}
              </div>

              <div className="flex items-center justify-between mb-4 border-b border-neutral-200 dark:border-neutral-800 pb-2">
                <h4 className="text-sm font-medium dark:text-white">Available models</h4>
                <button onClick={handleAddModel} className="flex items-center gap-1 px-3 py-1.5 bg-blue-50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400 text-xs font-bold rounded-sm hover:bg-blue-100 dark:hover:bg-blue-900/40 transition-colors">
                  <Plus size={14} />
                  Add model
                </button>
              </div>

              <div className="space-y-4">
                {current.models.map((model) => (
                  <div key={model.id} className={`p-4 border rounded-lg transition-colors ${model.is_active ? 'border-green-500 bg-green-50/50 dark:bg-green-900/10 shadow-xs' : 'border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950'}`}>
                    <div className="flex justify-between items-start mb-4">
                      <button
                        onClick={() => handleUpdateModel(model.id, 'is_active', true)}
                        className={`flex items-center gap-2 text-xs font-medium px-3 py-1.5 rounded-full transition-colors ${model.is_active ? 'bg-green-100 text-green-700 dark:bg-green-900/50 dark:text-green-400' : 'bg-neutral-100 text-neutral-500 hover:bg-neutral-200 dark:bg-neutral-900 dark:hover:bg-neutral-800 dark:text-neutral-400'}`}
                      >
                        {model.is_active ? <CheckCircle2 size={14} /> : <Circle size={14} />}
                        {model.is_active ? 'In use' : 'Use this model'}
                      </button>
                      <button type="button" aria-label={`Delete ${model.name}`} onClick={() => handleDeleteModel(model.id)} className="text-neutral-400 hover:text-red-500 p-1">
                        <Trash size={16} />
                      </button>
                    </div>

                    <div className="grid grid-cols-2 gap-4">
                      <div>
                        <Field label="Display name">
                          <input value={model.name} onChange={(e) => handleUpdateModel(model.id, 'name', e.target.value)} className={inputClass} placeholder="e.g. GPT-4o Vision" />
                        </Field>
                      </div>
                      <div>
                        <Field label="Model ID">
                          <input value={model.model_name} onChange={(e) => handleUpdateModel(model.id, 'model_name', e.target.value)} className={inputClass} placeholder="e.g. gpt-4o" />
                        </Field>
                        {current.provider === 'custom' && <p className={hintClass}>Exactly as the server lists it.</p>}
                      </div>
                    </div>

                    <div className="flex items-center justify-between mt-4 bg-neutral-50 dark:bg-neutral-900/30 p-3 rounded-sm">
                      <label className="flex items-center gap-2 text-xs font-bold text-neutral-700 dark:text-neutral-300 cursor-pointer">
                        <input type="checkbox" checked={model.vision_capable} onChange={(e) => handleUpdateModel(model.id, 'vision_capable', e.target.checked)} className="w-4 h-4 accent-blue-600" />
                        <Eye size={16} className={model.vision_capable ? 'text-blue-500' : 'text-neutral-400'} />
                        Vision capable
                      </label>
                      <div className="flex items-center gap-3">
                        <label htmlFor={`reasoning-${model.id}`} className="text-xs font-medium text-neutral-600 dark:text-neutral-300">Reasoning</label>
                        <select id={`reasoning-${model.id}`} value={model.reasoning_effort || ''} onChange={(e) => handleUpdateModel(model.id, 'reasoning_effort', e.target.value)} className="bg-white dark:bg-neutral-950 border border-neutral-300 dark:border-neutral-700 text-xs px-2 py-1.5 dark:text-white focus:outline-hidden focus:border-blue-500">
                          <option value="">Default / none</option>
                          <option value="low">Low</option>
                          <option value="medium">Medium</option>
                          <option value="high">High</option>
                        </select>
                      </div>
                    </div>
                  </div>
                ))}
                {current.models.length === 0 && <div className="text-xs text-neutral-400 text-center py-8 bg-neutral-50 dark:bg-neutral-900/20 rounded-lg border border-dashed border-neutral-200 dark:border-neutral-800">No models added to this provider yet.</div>}
              </div>
            </div>
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center text-neutral-400 text-sm">
              <Settings2 size={48} className="mb-4 opacity-20" />
              Select or add a provider from the sidebar
            </div>
          )}

          <div className="p-4 border-t border-neutral-100 dark:border-neutral-800 shrink-0">
            <button onClick={handleSave} disabled={saving || !current} className="w-full flex items-center justify-center gap-2 bg-blue-600 text-white px-4 py-3 hover:bg-blue-700 transition-colors text-sm font-medium disabled:opacity-50">
              <Save size={16} />
              {saving ? 'Saving...' : 'Save AI settings'}
            </button>
          </div>
        </div>
        </fieldset>
      </div>
      {isDiscarding && <ConfirmActionDialog title="Close without saving?" message="Your changes to the AI settings, including any keys you typed, will be lost."
        actionLabel="Discard changes" cancelLabel="Keep editing" onClose={() => setIsDiscarding(false)} onConfirm={onClose} />}
    </div>
  );

  return createPortal(modalContent, document.body);
}
