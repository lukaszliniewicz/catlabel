import React, { useState } from 'react';
import { useStore } from '../store';
import { useShallow } from 'zustand/react/shallow';
import { useDialogAccessibility } from '../utils/useDialogAccessibility';
import { printerLabel } from '../domain/printer';
import PrinterModelList from './PrinterModelList';
import PrinterScanResult from './PrinterScanResult';
import { Printer, Sparkles, Search, ChevronRight, Loader2, Bot, ArrowLeft, CheckCircle } from 'lucide-react';

export default function OnboardingWizard() {
  const apiError = useStore(state => state.apiError);
  const clearApiError = useStore(state => state.clearApiError);
  const completeOnboarding = useStore(state => state.completeOnboarding);
  const dialogRef = useDialogAccessibility(completeOnboarding);
  const {
    selectedPrinterInfo,
    setSelectedPrinter,
    addManualPrinter,
    setShowAiConfig
  } = useStore(useShallow((state) => ({
    selectedPrinterInfo: state.selectedPrinterInfo, setSelectedPrinter: state.setSelectedPrinter,
    addManualPrinter: state.addManualPrinter, setShowAiConfig: state.setShowAiConfig
  })));

  const [step, setStep] = useState(1);
  const scan = useStore(state => state.printerScan);
  const scanPrinters = useStore(state => state.scanPrinters);
  const isScanning = scan.status === 'scanning';
  const [manualStep, setManualStep] = useState('off'); // 'off', 'model', 'added'

  const finishOnboarding = () => completeOnboarding();

  const selectPrinter = async (printerObj) => {
    await setSelectedPrinter(printerObj.address, printerObj);
    setStep(2);
  };

  const handleAddManual = async (info) => {
    const address = `manual-${info.model_id || info.model}`;
    const manualPrinter = {
      ...info,
      name: `Offline: ${info.name}`,
      address: address,
      transport: 'offline',
      model_id: info.model_id || info.model,
    };

    addManualPrinter(manualPrinter);
    await setSelectedPrinter(manualPrinter.address, manualPrinter);
    setManualStep('added');
  };

  return (
    <div className="fixed inset-0 bg-black/60 z-100 flex items-center justify-center p-4 backdrop-blur-xs">
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-label="Welcome setup" tabIndex={-1} className="bg-white dark:bg-neutral-950 w-full max-w-3xl rounded-xl shadow-2xl flex flex-col border border-neutral-200 dark:border-neutral-800 overflow-y-auto max-h-[90dvh]">

        <div className="bg-neutral-50 dark:bg-neutral-900 border-b border-neutral-200 dark:border-neutral-800 p-6 flex items-center justify-between shrink-0">
          <div>
            <h2 className="text-2xl font-serif tracking-tight dark:text-white">Welcome to CatLabel Studio</h2>
            <p className="text-sm text-neutral-500 mt-1">Printer and AI setup are optional. You can start designing immediately.</p>
          </div>
          <div className="flex items-center gap-2 text-sm font-medium">
            <span className={step >= 1 ? 'text-blue-600 dark:text-blue-400' : 'text-neutral-400'}>1. Printer</span>
            <ChevronRight size={14} className="text-neutral-300 dark:text-neutral-700" />
            <span className={step >= 2 ? 'text-blue-600 dark:text-blue-400' : 'text-neutral-400'}>2. AI assistant</span>
          </div>
        </div>

        {step === 1 && (
          <div className="p-8 flex-1 flex flex-col gap-6 relative overflow-hidden">
            
            {/* --- MAIN MENU --- */}
            {!isScanning && manualStep === 'off' && (
              <div className="flex-1 flex flex-col animate-in fade-in duration-300">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  
                  {/* Logo Card */}
                  <div className="hidden flex-col items-center justify-center gap-3 p-6 border-2 border-neutral-100 sm:flex dark:border-neutral-800 rounded-xl bg-neutral-50 dark:bg-neutral-900/50">
                    <img src="/logo.webp" alt="CatLabel" className="w-16 h-16 drop-shadow-md" draggable={false} />
                    <div className="text-center">
                      <h3 className="font-serif font-bold text-sm dark:text-white tracking-tight">CatLabel Studio</h3>
                      <p className="text-xs text-neutral-500 mt-1">Setup wizard</p>
                    </div>
                  </div>

                  {/* Scan Card */}
                  <button
                    onClick={scanPrinters}
                    className="flex flex-col items-center justify-center gap-3 p-6 border-2 border-neutral-200 dark:border-neutral-800 rounded-xl hover:border-blue-500 hover:bg-blue-50 dark:hover:bg-blue-900/20 transition-all group"
                  >
                    <Search size={32} className="text-blue-500 group-hover:scale-110 transition-transform" />
                    <div className="text-center">
                      <h3 className="font-medium text-sm dark:text-white">Scan Bluetooth</h3>
                      <p className="text-xs text-neutral-500 mt-1">Ensure printer is turned on</p>
                    </div>
                  </button>

                  {/* Manual Card */}
                  <button
                    onClick={() => setManualStep('model')}
                    className="flex flex-col items-center justify-center gap-3 p-6 border-2 border-neutral-200 dark:border-neutral-800 rounded-xl hover:border-emerald-500 hover:bg-emerald-50 dark:hover:bg-emerald-900/20 transition-all group"
                  >
                    <Printer size={32} className="text-emerald-500 group-hover:scale-110 transition-transform" />
                    <div className="text-center">
                      <h3 className="font-medium text-sm dark:text-white">Manual setup</h3>
                      <p className="text-xs text-neutral-500 mt-1">Choose a model, connect it later</p>
                    </div>
                  </button>

                </div>

                <div className="mt-6"><PrinterScanResult onChosen={() => setStep(2)} /></div>

                {scan.devices.length > 0 && (
                  <ul className="mt-3">
                    {scan.devices.map(printer => <li key={printer.address}>
                      <button type="button" onClick={() => selectPrinter(printer)} className="flex min-h-11 w-full items-center justify-between gap-3 border-t border-neutral-200 px-2 py-2 text-left hover:bg-blue-50 dark:border-neutral-800 dark:hover:bg-blue-900/20">
                        <span>
                          <span className="block text-sm font-semibold dark:text-white">{printerLabel(printer, scan.devices)}</span>
                          <span className="block text-xs text-neutral-600 dark:text-neutral-400">{printer.width_mm} mm</span>
                        </span>
                        <ChevronRight className="text-blue-500" size={16} />
                      </button>
                    </li>)}
                  </ul>
                )}
              </div>
            )}

            {/* --- SCANNING LOADING VIEW --- */}
            {isScanning && (
              <div className="flex flex-col justify-center items-center py-12 text-neutral-500 gap-4 flex-1">
                <Loader2 className="animate-spin text-blue-500" size={32} /> 
                <span className="text-sm font-medium">Searching for Bluetooth printers...</span>
              </div>
            )}

            {/* --- MANUAL SETUP: MODEL SELECTION --- */}
            {!isScanning && manualStep === 'model' && (
              <div>
                <button type="button" onClick={() => setManualStep('off')} className="mb-4 flex min-h-11 items-center gap-1 text-sm font-medium text-neutral-600 hover:text-neutral-900 dark:text-neutral-300 dark:hover:text-white">
                  <ArrowLeft size={14} /> Back
                </button>
                <p className="mb-4 text-sm leading-relaxed text-neutral-700 dark:text-neutral-300">An offline profile sets the label width and resolution, so you can design before the printer is connected. Match the model on the device exactly: printers that look alike can differ.</p>
                <PrinterModelList onChoose={handleAddManual} />
              </div>
            )}

            {/* --- MANUAL SETUP: ADDED SUCCESS --- */}
            {!isScanning && manualStep === 'added' && (
              <div className="flex flex-col items-center justify-center py-6 gap-6 text-center animate-in zoom-in-95 duration-300 flex-1">
                 <div className="w-16 h-16 bg-green-100 dark:bg-green-900/30 text-green-500 rounded-full flex items-center justify-center">
                   <CheckCircle size={32} />
                 </div>
                 <div>
                   <h3 className="text-xl font-serif dark:text-white mb-2">Profile added</h3>
                   <p className="text-sm text-neutral-500">The offline printer profile has been successfully added to your workspace.</p>
                 </div>
                 <div className="flex w-full gap-4 mt-2 max-w-sm">
                   <button onClick={() => setManualStep('model')} className="flex-1 py-3 text-sm font-medium border border-neutral-300 dark:border-neutral-700 text-neutral-600 dark:text-neutral-400 hover:bg-neutral-100 dark:hover:bg-neutral-800 transition-colors">
                     Add another
                   </button>
                   <button onClick={() => setStep(2)} className="flex-1 py-3 bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 flex justify-center items-center gap-2 transition-colors">
                     Continue <ChevronRight size={16} />
                   </button>
                 </div>
              </div>
            )}

          </div>
        )}

        {/* --- STEP 2: AI CONFIG --- */}
        {step === 2 && (
          <div className="p-8 flex-1 flex flex-col items-center justify-center text-center gap-6">
            <div className="w-16 h-16 bg-blue-100 dark:bg-blue-900/30 text-blue-600 dark:text-blue-400 rounded-full flex items-center justify-center">
              <Bot size={32} />
            </div>
            <div>
              {selectedPrinterInfo && <p className="mb-4 text-sm">Selected: {selectedPrinterInfo.name} — {selectedPrinterInfo.transport === 'offline' ? 'offline profile' : 'discovered device, connects when printing'}</p>}
              <h3 className="text-xl font-serif dark:text-white mb-2">Configure your AI layout assistant</h3>
              <p className="text-sm text-neutral-500 max-w-md mx-auto leading-relaxed mb-4">
                CatLabel includes an advanced AI Agent that can instantly design labels, configure permutations, and inject variables based on plain English requests.
              </p>
              <div className="bg-blue-50 dark:bg-blue-950/30 border border-blue-200 dark:border-blue-900 p-4 rounded-sm text-left text-xs text-neutral-600 dark:text-neutral-400">
                <p className="mb-2"><strong>Cloud APIs:</strong> Connect OpenAI, Gemini, or Vertex AI instantly.</p>
                <p><strong>Local inference (free):</strong> You can use apps like <em>LM Studio</em> by selecting the "Custom" provider in the settings and pointing it to <code>http://localhost:1234/v1</code>.</p>
              </div>
            </div>

            <div className="flex w-full gap-4 mt-4 max-w-md">
              <button
                onClick={() => finishOnboarding()}
                className="flex-1 py-3 text-sm font-medium border border-neutral-300 dark:border-neutral-700 text-neutral-600 dark:text-neutral-400 hover:bg-neutral-100 dark:hover:bg-neutral-800 transition-colors"
              >
                Skip for now
              </button>
              <button
                onClick={() => {
                  finishOnboarding();
                  setShowAiConfig(true);
                }}
                className="flex-2 py-3 bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 flex justify-center items-center gap-2 transition-colors"
              >
                <Sparkles size={16} /> Configure AI Keys
              </button>
            </div>
          </div>
        )}

        {apiError && <div role="alert" className="mx-4 mb-4 border border-red-400 p-3 text-sm text-red-800 dark:text-red-200">
          <p>{apiError}</p><button type="button" onClick={clearApiError} className="mt-2 underline">Dismiss setup error</button>
        </div>}
        <div className="shrink-0 border-t border-neutral-200 dark:border-neutral-800 p-4 flex justify-end">
          <button type="button" onClick={completeOnboarding} className="border border-blue-500 px-4 py-3 text-sm font-semibold text-blue-700 dark:text-blue-300">Start designing</button>
        </div>
      </div>
    </div>
  );
}
