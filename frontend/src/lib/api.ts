export type Job = {
  opened_at?: string | null;
  applied_at?: string | null;
  id: number;
  title: string | null;
  profession: string | null;
  description: string | null;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  salary_raw: string | null;
  salary_period: string | null;
  salary_axis_usd: number | null;
  employment_type: string | null;
  work_format: string | null;
  location: string | null;
  experience: string | null;
  skills: string[] | null;
  contact: string | null;
  telegram_username: string | null;
  published_at: string;
  discovered_at: string;
  source_id: number | null;
  original_url: string | null;
  original_text: string | null;
  matched_keywords: string[] | null;
  status: string;
  is_favorite: boolean;
  relevance_score: number;
  duplicates_count: number;
  is_duplicate: boolean;
  created_at: string;
  updated_at: string;
  source_usernames: string[];
  publications_count: number;
  publications?: JobPublication[];
};

export type JobPublication = {
  contact?: string | null;
  telegram_username?: string | null;
  id: number;
  source_id: number | null;
  source_username: string | null;
  source_title: string | null;
  telegram_chat_id: number | null;
  telegram_message_id: number | null;
  message_url: string | null;
  published_at: string | null;
  original_text: string | null;
  is_primary: boolean;
  similarity: number;
};

export type Page<T> = { items: T[]; total: number; page: number; page_size: number; pages: number };

export type Source = {
  id: number;
  telegram_chat_id: number | null;
  username: string;
  title: string | null;
  source_type: string;
  link: string | null;
  description: string | null;
  status: string;
  initial_import_days: number;
  last_message_id: number | null;
  last_message_at: string | null;
  last_import_at: string | null;
  last_checked_at: string | null;
  last_error: string | null;
  messages_total: number;
  jobs_total: number;
  history_loaded: boolean;
  created_at: string;
  updated_at: string;
};

export type SourceMessage = {
  id: number; telegram_message_id: number; text: string | null; message_url: string | null;
  published_at: string; is_processed: boolean; is_matched: boolean | null; relevance_score: number | null;
};

export type SourceStats = {
  source: Source; messages_processed: number; messages_unprocessed: number; messages_matched: number;
  jobs_count: number; last_message_at: string | null; last_import_at: string | null; last_error: string | null; status: string;
};

export type SearchQuery = {
  id: number; query: string; is_active: boolean; last_run_at: string | null; last_status: string | null;
  last_error: string | null; results_count: number; created_at: string; updated_at: string;
};

export type Candidate = {
  id: number; username: string; title: string | null; link: string | null; community_type: string;
  description: string | null; inferred_topic: string | null; matched_query: string | null; origin: string;
  origin_url: string | null; participants_count: number | null; telegram_chat_id: number | null; status: string;
  validation_error: string | null; discovered_at: string | null; last_checked_at: string | null; created_at: string;
};

export type DiscoverySearchResult = {
  query: string; query_id: number | null; discovered: number; updated: number;
  candidates: Candidate[]; status: string; error: string | null;
};

export type KeywordGroup = {
  id: number; name: string; description: string | null; match_mode: 'any' | 'all'; priority: number;
  is_active: boolean; case_sensitive: boolean; whole_word: boolean; keywords: Keyword[]; created_at: string; updated_at: string;
};

export type Keyword = {
  id: number; group_id: number | null; value: string; kind: 'positive' | 'synonym' | 'negative';
  synonyms: string[] | null; language: string | null; is_active: boolean; priority: number; weight: number;
  matches_count: number; created_at: string; updated_at: string;
};

export type KeywordTest = {
  matched: boolean; excluded: boolean; matched_terms: string[]; excluded_terms: string[];
  relevance_score: number; groups: { group_id: number | null; group_name: string; matched: boolean; excluded: boolean; matched_terms: string[]; excluded_terms: string[]; score: number }[];
  used_fallback_no_rules: boolean;
};

export type Statistics = {
  total_jobs: number; new_jobs: number; unique_jobs_count: number; duplicates_count: number; jobs_today: number;
  sources_total: number; sources_active: number; active_parsers: number; days: number; generated_at: string;
  jobs_by_day: { date: string; count: number }[];
  top_professions: { profession: string; count: number }[];
  salary_distribution: { bucket: string; bucket_label: string; count: number }[];
  source_activity: { quality?: number | null; ad_count?: number; repeat_count?: number; source_id: number; username: string; title: string | null; status: string; messages_total: number; jobs_total: number; last_message_at: string | null }[];
  new_publications: number; publications_total: number;
};

export type CollectorStatus = {
  status: string; instance_id: string | null; worker_mode: string | null; telegram_username: string | null;
  telegram_phone_masked: string | null; started_at: string | null; last_heartbeat_at: string | null;
  last_message_at: string | null; last_import_at: string | null; last_error_at: string | null; last_error: string | null;
  messages_processed: number; jobs_found: number; messages_today: number; active_sources: number; queue_size: number;
  stop_requested_at: string | null; flood_wait_until: string | null; auth_state: string; last_reconnect_at: string | null; is_stale: boolean;
};

export type ParserLog = {
  id: number; component: string; level: string; event: string; message_id: number | null; job_id: number | null;
  source_id: number | null; message: string | null; details: Record<string, unknown> | null; duration_ms: number | null; created_at: string;
};

export type ParserStatus = {
  collector: CollectorStatus; queue: { pending?: number; failed?: number; lag_seconds?: number; enabled: boolean; size: number | null };
  backend: { status: string; version: string; database: string; redis: string };
  last_import_at: string | null; errors_recent: ParserLog[]; hints: string[];
};

export type TelegramAuthStatus = {
  app_configured: boolean; auto_collect: boolean; paused: boolean;
  is_authorized: boolean; auth_state: string; phone_masked: string | null; telegram_username: string | null;
  telegram_user_id: number | null; authorized_at: string | null; collector_status: string; active_sources: number;
  pending_flow_id: string | null; pending_stage: string | null;
};

export type TelegramStep = { flow_id: string | null; stage: string; phone_masked: string | null; message: string | null };

export type User = {
  id: number; email: string | null; username: string; role: string; provider?: string | null;
  approval_status?: 'pending' | 'approved' | 'rejected' | string;
  is_active: boolean; created_at: string;
};
export type Settings = {
  timezone: string; locale: string; theme: string; default_currency: string;
  notifications_enabled: boolean; min_relevance_score: number; jobs_page_size: number;
};
export type TokenResponse = { access_token: string; refresh_token: string; token_type: string; expires_in: number; user: User & { settings?: Settings | null } };
export type RegisterResponse = { challenge_id: string; expires_in: number; resend_after: number };
export type LoginProvider = 'google' | 'telegram';
export type AdminUserList = { items: User[]; total: number; pending: number };

export const TOKEN_KEY = 'access_token';
export const REFRESH_KEY = 'refresh_token';
export const API_BASE_KEY = 'jobagg_api_base';

export function getApiBase(): string {
  if (typeof localStorage !== 'undefined') {
    const stored = localStorage.getItem(API_BASE_KEY);
    if (stored) return stored.replace(/\/$/, '');
  }
  const fromEnv = (import.meta as unknown as { env?: Record<string, string> }).env?.VITE_API_BASE_URL || '';
  return fromEnv.replace(/\/$/, '');
}

export function setApiBase(value: string): void {
  const cleaned = value.trim().replace(/\/$/, '');
  if (cleaned) localStorage.setItem(API_BASE_KEY, cleaned);
  else localStorage.removeItem(API_BASE_KEY);
}

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(message: string, status: number, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

function apiRoot(): string { return `${getApiBase()}/api`; }

/** Resolves the active API base URL (exported for diagnostics and tests). */
export function apiBaseUrl(): string { return apiRoot(); }

let refreshInFlight: Promise<boolean> | undefined;

async function refreshTokens(): Promise<boolean> {
  const token = localStorage.getItem(REFRESH_KEY);
  if (!token) return false;
  if (!refreshInFlight) {
    refreshInFlight = fetch(`${apiRoot()}/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: token }),
    })
      .then(async (res) => {
        if (!res.ok) return false;
        const data = await res.json();
        if (data.access_token) localStorage.setItem(TOKEN_KEY, data.access_token);
        if (data.refresh_token) localStorage.setItem(REFRESH_KEY, data.refresh_token);
        return true;
      })
      .catch(() => false)
      .finally(() => { refreshInFlight = undefined; });
  }
  return refreshInFlight;
}

export async function request<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json');
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) headers.set('Authorization', `Bearer ${token}`);
  let response: Response;
  try {
    response = await fetch(`${apiRoot()}${path}`, { ...init, headers });
  } catch {
    throw new ApiError('Не удалось связаться с сервером. Проверьте соединение и адрес API.', 0);
  }
  if (response.status === 401 && retry && (await refreshTokens())) {
    return request<T>(path, init, false);
  }
  if (!response.ok) {
    let message = response.statusText || 'Ошибка запроса';
    let detail: unknown;
    try {
      const body = await response.json();
      detail = body.detail ?? body;
      if (typeof detail === 'string') message = detail;
      else if (Array.isArray(detail)) message = detail.map((item: { msg?: string }) => item.msg || '').filter(Boolean).join('; ') || message;
    } catch { /* body is not JSON */ }
    if (response.status === 401) {
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(REFRESH_KEY);
      if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('jobagg:unauthorized'));
    }
    throw new ApiError(message, response.status, detail);
  }
  if (response.status === 204) return undefined as T;
  const type = response.headers.get('content-type') || '';
  if (type.includes('text/csv') || type.includes('text/plain')) return (await response.text()) as T;
  return (await response.json()) as T;
}

const send = (method: string) => <T,>(path: string, data?: unknown): Promise<T> =>
  request<T>(path, { method, body: data === undefined ? undefined : JSON.stringify(data) });
const get = <T>(path: string) => request<T>(path);

function qs(params: Record<string, unknown>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '' || value === false) continue;
    search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : '';
}

export const api = {
  auth: {
    providers: () => get<Record<LoginProvider | 'email', boolean>>('/auth/providers'),
    start: (provider: LoginProvider) => send('POST')<{ url: string }>(`/auth/oidc/${provider}/start`),
    finish: (provider: LoginProvider, code: string, state: string) =>
      send('POST')<TokenResponse>(`/auth/oidc/${provider}/finish`, { code, state }),
    verify: (challenge_id: string, code: string) =>
      send('POST')<TokenResponse>('/auth/register/verify', { challenge_id, code }),
    resend: (challenge_id: string) => send('POST')<RegisterResponse>('/auth/register/resend', { challenge_id }),
    register: (data: { email: string; password: string; username?: string }) => send('POST')<RegisterResponse>('/auth/register', data),
    login: (data: { email: string; password: string }) => send('POST')<TokenResponse>('/auth/login', data),
    me: () => get<User & { settings?: Settings | null }>('/auth/me'),
    updateMe: (data: unknown) => send('PATCH')<unknown>('/auth/me', data),
  },
  admin: {
    users: (params: Record<string, unknown> = {}) => get<AdminUserList>(`/admin/users${qs(params)}`),
    approve: (id: number) => send('POST')<User>(`/admin/users/${id}/approve`),
    reject: (id: number) => send('POST')<User>(`/admin/users/${id}/reject`),
  },
  settings: {
    get: () => get<Settings>('/settings'),
    update: (data: Partial<Settings>) => send('PATCH')<Settings>('/settings', data),
  },
  jobs: {
    activity: (id: number, action: 'opened' | 'applied' | 'undo') => send('POST')<{action:string}>(`/jobs/${id}/activity/${action}`),
    list: (params: Record<string, unknown> = {}) => get<Page<Job>>(`/jobs${qs(params)}`),
    get: (id: number) => get<Job>(`/jobs/${id}`),
    update: (id: number, data: Record<string, unknown>) => send('PATCH')<Job>(`/jobs/${id}`, data),
    remove: (id: number) => send('DELETE')<{ detail: string }>(`/jobs/${id}`),
    favorite: (id: number, on: boolean) => send(on ? 'POST' : 'DELETE')<Job>(`/jobs/${id}/favorite`),
    setHidden: (id: number, hidden: boolean) => send(hidden ? 'POST' : 'DELETE')<{ hidden: boolean }>(`/jobs/${id}/hidden`),
  },
  sources: {
    list: (params: Record<string, unknown> = {}) => get<{ items: Source[]; total: number }>(`/sources${qs(params)}`),
    get: (id: number) => get<Source>(`/sources/${id}`),
    create: (data: Record<string, unknown>) => send('POST')<Source>('/sources', data),
    update: (id: number, data: Record<string, unknown>) => send('PATCH')<Source>(`/sources/${id}`, data),
    remove: (id: number) => send('DELETE')<{ detail: string; id: number }>(`/sources/${id}`),
    pause: (id: number) => send('POST')<Source>(`/sources/${id}/pause`),
    resume: (id: number) => send('POST')<Source>(`/sources/${id}/resume`),
    check: (id: number) => send('POST')<{ id: number; status: string; available: boolean | null; checked_at: string | null; detail: string }>(`/sources/${id}/check`),
    messages: (id: number, limit = 20) => get<SourceMessage[]>(`/sources/${id}/messages?limit=${limit}`),
    stats: (id: number) => get<SourceStats>(`/sources/${id}/stats`),
  },
  discovery: {
    list: (params: Record<string, unknown> = {}) => get<Page<Candidate>>(`/discovery${qs(params)}`),
    queries: () => get<SearchQuery[]>('/discovery/queries'),
    createQuery: (data: { query: string; is_active?: boolean }) => send('POST')<SearchQuery>('/discovery/queries', data),
    updateQuery: (id: number, data: Record<string, unknown>) => send('PATCH')<SearchQuery>(`/discovery/queries/${id}`, data),
    deleteQuery: (id: number) => send('DELETE')<{ detail: string }>(`/discovery/queries/${id}`),
    search: (data: { query?: string; query_id?: number; limit?: number }) => send('POST')<DiscoverySearchResult>('/discovery/search', data),
    runQuery: (id: number) => send('POST')<DiscoverySearchResult>(`/discovery/queries/${id}/run`),
    approve: (id: number) => send('POST')<Candidate>(`/discovery/candidates/${id}/approve`),
    reject: (id: number) => send('POST')<Candidate>(`/discovery/candidates/${id}/reject`),
    verify: (id: number) => send('POST')<{ id: number; username: string; status: string; available: boolean | null; detail: string | null }>(`/discovery/candidates/${id}/verify`),
  },
  keywords: {
    list: () => get<KeywordGroup[]>('/keywords'),
    create: (data: Record<string, unknown>) => send('POST')<Keyword>('/keywords', data),
    update: (id: number, data: Record<string, unknown>) => send('PATCH')<Keyword>(`/keywords/${id}`, data),
    remove: (id: number) => send('DELETE')<{ detail: string }>(`/keywords/${id}`),
    test: (text: string, group_id?: number) => send('POST')<KeywordTest>('/keywords/test', { text, group_id }),
  },
  groups: {
    list: () => get<KeywordGroup[]>('/keyword-groups'),
    create: (data: Record<string, unknown>) => send('POST')<KeywordGroup>('/keyword-groups', data),
    update: (id: number, data: Record<string, unknown>) => send('PATCH')<KeywordGroup>(`/keyword-groups/${id}`, data),
    remove: (id: number) => send('DELETE')<{ detail: string }>(`/keyword-groups/${id}`),
  },
  statistics: (days = 14) => get<Statistics>(`/statistics?days=${days}`),
  dashboard: (days = 14) => get<Statistics>(`/statistics/dashboard?days=${days}`),
  parser: {
    retry: () => send('POST')<{retried:number}>('/parser/retry'),
    status: () => get<ParserStatus>('/parser/status'),
    start: () => send('POST')<{ status: string; message: string; enqueued: boolean | null; command: string | null }>('/parser/start'),
    stop: () => send('POST')<{ status: string; message: string }>('/parser/stop'),
    logs: (params: Record<string, unknown> = {}) => get<ParserLog[]>(`/parser/logs${qs(params)}`),
  },
  telegram: {
    status: () => get<TelegramAuthStatus>('/telegram/auth/status'),
    startQr: () => send('POST')<{ flow_id: string; image: string }>('/telegram/qr'),
    checkQr: (flow_id: string) => send('POST')<TelegramStep>('/telegram/qr/status', { flow_id }),
    sendCode: (data: { api_id?: number; api_hash?: string; phone: string }) => send('POST')<TelegramStep>('/telegram/credentials', data),
    verifyCode: (data: { flow_id: string; code: string }) => send('POST')<TelegramStep>('/telegram/credentials/verify-code', data),
    password: (data: { flow_id: string; password: string }) => send('POST')<TelegramStep>('/telegram/credentials/password', data),
    logout: () => send('POST')<{ detail: string }>('/telegram/logout'),
  },
  health: () => get<{ status: string; version: string; database: string; redis: string }>('/health'),
};

