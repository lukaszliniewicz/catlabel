export interface ApiRequestErrorDetails {
  status?: number | undefined;
  stage?: string | undefined;
  technicalDetail?: string | undefined;
  suggestion?: string | undefined;
  errorId?: string | undefined;
  deliveryUncertain?: boolean | undefined;
}

export class ApiRequestError extends Error {
  readonly status: number | undefined;
  readonly stage: string | undefined;
  readonly technicalDetail: string | undefined;
  readonly suggestion: string | undefined;
  readonly errorId: string | undefined;
  readonly deliveryUncertain: boolean | undefined;

  constructor(message: string, details: ApiRequestErrorDetails = {}) {
    super(message);
    this.name = 'ApiRequestError';
    this.status = details.status;
    this.stage = details.stage;
    this.technicalDetail = details.technicalDetail;
    this.suggestion = details.suggestion;
    this.errorId = details.errorId;
    this.deliveryUncertain = details.deliveryUncertain;
  }
}

type UnknownRecord = Record<string, unknown>;

const isRecord = (value: unknown): value is UnknownRecord => (
  value !== null && typeof value === 'object' && !Array.isArray(value)
);

const stringField = (value: UnknownRecord, field: string): string | undefined => {
  const candidate = value[field];
  return typeof candidate === 'string' ? candidate : undefined;
};

const detailText = (value: unknown): string => {
  if (typeof value === 'string') return value;
  if (Array.isArray(value)) {
    return value
      .map((item: unknown) => {
        if (isRecord(item)) {
          const problem = stringField(item, 'msg') || stringField(item, 'message');
          const field: unknown = Array.isArray(item.loc) ? item.loc.at(-1) : undefined;
          if (problem) return typeof field === 'string' && field !== 'body' ? `${field}: ${problem}` : problem;
          return detailText(item);
        }
        return detailText(item);
      })
      .filter((item: string) => Boolean(item))
      .join('; ');
  }
  if (isRecord(value)) {
    const message = stringField(value, 'message');
    if (message) return message;
    const error = stringField(value, 'error');
    if (error) return error;
    try {
      return JSON.stringify(value) ?? '';
    } catch {
      return '';
    }
  }
  return '';
};

export const apiErrorFromResponse = async (
  response: Pick<Response, 'status' | 'text'>,
  fallback = 'Request failed',
): Promise<ApiRequestError> => {
  let payload: unknown = null;
  let responseText = '';

  try {
    responseText = await response.text();
    payload = responseText ? JSON.parse(responseText) : null;
  } catch {
    // Plain-text and empty error responses are valid failure modes.
  }

  const topLevel = isRecord(payload) ? payload : null;
  const detailCandidate = topLevel?.detail;
  const detail: unknown = detailCandidate ?? payload;
  const structured = isRecord(detail) ? detail : {};
  const message = stringField(structured, 'message')
    || detailText(detail)
    || responseText.trim()
    || `${fallback} (HTTP ${response.status})`;

  return new ApiRequestError(message, {
    status: response.status,
    stage: stringField(structured, 'stage'),
    technicalDetail: stringField(structured, 'error'),
    suggestion: stringField(structured, 'suggestion'),
    errorId: stringField(structured, 'error_id'),
    deliveryUncertain: typeof structured.delivery_uncertain === 'boolean'
      ? structured.delivery_uncertain
      : undefined,
  });
};

const checkServerHealth = async (): Promise<boolean> => {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 2000);
  try {
    const response = await fetch('/api/health', {
      headers: { 'X-CatLabel-Client': '1' },
      cache: 'no-store',
      signal: controller.signal,
    });
    return response.ok;
  } catch {
    return false;
  } finally {
    window.clearTimeout(timeout);
  }
};

const errorMessage = (error: unknown): string | undefined => {
  if (
    error !== null
    && (typeof error === 'object' || typeof error === 'function')
    && 'message' in error
    && typeof error.message === 'string'
  ) {
    return error.message;
  }
  return undefined;
};

const isNetworkFetchError = (error: unknown): boolean => (
  error instanceof TypeError
  || /failed to fetch|networkerror|network request failed|load failed/i.test(errorMessage(error) || '')
);

export interface PrintProblem {
  message: string;
  /** What the user can do about it. */
  advice?: string;
  /** For whoever looks for the cause. */
  details?: string[];
}

const CHECK_PAPER = 'Look at what came out before you print again, or you may get labels twice.';

export const describePrintError = async (
  error: unknown,
  healthCheck: () => boolean | Promise<boolean> = checkServerHealth,
): Promise<PrintProblem> => {
  if (error instanceof ApiRequestError) {
    const advice = [
      error.stage === 'frontend_request'
        ? `The browser stopped waiting, but the printer may still be working. ${CHECK_PAPER}` : undefined,
      error.suggestion,
    ].filter(Boolean).join(' ');
    return {
      message: error.message,
      ...(advice ? { advice } : {}),
      details: [
        error.technicalDetail && error.technicalDetail !== error.message ? error.technicalDetail : null,
        error.stage ? `Stage: ${error.stage}` : null,
        error.status ? `HTTP ${error.status}` : null,
        error.errorId ? `Reference: ${error.errorId}` : null,
      ].filter(line => line !== null),
    };
  }

  if (isNetworkFetchError(error)) {
    const details = [`Browser: ${errorMessage(error) || 'Network request failed'}`];
    return await healthCheck()
      ? {
        message: 'The browser lost contact with CatLabel while it was printing.',
        advice: `The printer may still be working. ${CHECK_PAPER} The CatLabel window shows any Bluetooth error.`,
        details,
      }
      : {
        message: 'CatLabel stopped while it was printing.',
        advice: `Some labels may already have printed. ${CHECK_PAPER} Start CatLabel again; its window shows what went wrong.`,
        details,
      };
  }

  return { message: errorMessage(error) || 'An unknown error occurred while printing.' };
};
