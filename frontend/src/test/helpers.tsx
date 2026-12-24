import React from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, type RenderOptions } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { vi } from 'vitest';
import { AuthContext, type AuthUser } from '../hooks/useAuth';

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0, staleTime: 0 }, mutations: { retry: false } },
  });
}

export function renderPage(
  ui: React.ReactElement,
  { route = '/', token = 'test-token', auth }: RenderOptions & { route?: string; token?: string | null; auth?: Partial<AuthUser> | null } = {},
) {
  if (token) localStorage.setItem('access_token', token);
  const client = makeQueryClient();
  const content = auth === undefined ? ui : (
    <AuthContext.Provider
      value={{
        user: auth === null ? null : {
          id: 1,
          email: 'admin@example.local',
          username: 'admin',
          role: 'admin',
          approval_status: 'approved',
          is_active: true,
          created_at: '2026-12-20T00:00:00Z',
          ...auth,
        },
        isLoading: false,
        logout: () => undefined,
      }}
    >
      {ui}
    </AuthContext.Provider>
  );
  return {
    client,
    ...render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[route]}>{content}</MemoryRouter>
      </QueryClientProvider>,
    ),
  };
}

export type MockReply = { status?: number; body?: unknown; text?: string; contentType?: string };

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

export function installFetchMock(handler: (url: string, init: RequestInit) => MockReply | Promise<MockReply>) {
  const calls: { url: string; method: string; body: unknown }[] = [];
  const mock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
    const method = (init.method || 'GET').toUpperCase();
    const normalizedInit: RequestInit = { ...init, method };
    const rawBody = init.body;
    let parsed: unknown;
    if (typeof rawBody === 'string' && rawBody) {
      try { parsed = JSON.parse(rawBody); } catch { parsed = rawBody; }
    }
    calls.push({ url, method, body: parsed });
    const reply = await handler(url, normalizedInit);
    if (reply.status === 204) return new Response(null, { status: 204 });
    if (reply.text !== undefined) {
      return new Response(reply.text, { status: reply.status ?? 200, headers: { 'Content-Type': reply.contentType ?? 'text/csv' } });
    }
    return jsonResponse(reply.body, reply.status ?? 200);
  });
  vi.stubGlobal('fetch', mock);
  Object.defineProperty(window, 'fetch', { value: mock, writable: true, configurable: true });
  return { mock, calls };
}

export function makePage<T>(items: T[], extra: Partial<{ total: number; page: number; page_size: number; pages: number }> = {}) {
  return { items, total: items.length, page: 1, page_size: 20, pages: 1, ...extra };
}

export function sampleJob(overrides: Record<string, unknown> = {}) {
  return {
    id: 1,
    title: 'Python Developer',
    profession: 'developer',
    description: 'FastAPI backend',
    salary_min: 1500,
    salary_max: 2500,
    salary_currency: 'USD',
    salary_raw: '$1500–2500',
    salary_period: 'month',
    salary_axis_usd: 2000,
    employment_type: 'full_time',
    work_format: 'remote',
    location: 'Москва',
    experience: '1–3 года',
    skills: ['Python', 'FastAPI'],
    contact: '@hr_python',
    telegram_username: 'hr_python',
    published_at: '2026-12-20T10:00:00Z',
    discovered_at: '2026-12-20T10:01:00Z',
    source_id: 1,
    original_url: 'https://t.me/pythonjobs/42',
    original_text: 'Ищем Python разработчика, FastAPI, $1500–2500',
    matched_keywords: ['python', 'fastapi'],
    status: 'new',
    is_favorite: false,
    relevance_score: 0.8,
    duplicates_count: 0,
    is_duplicate: false,
    created_at: '2026-12-20T10:01:00Z',
    updated_at: '2026-12-20T10:01:00Z',
    source_usernames: ['pythonjobs'],
    publications_count: 1,
    ...overrides,
  };
}

export function sampleSource(overrides: Record<string, unknown> = {}) {
  return {
    id: 1,
    telegram_chat_id: null,
    username: 'pythonjobs',
    title: 'Python Jobs',
    source_type: 'channel',
    link: 'https://t.me/pythonjobs',
    description: null,
    status: 'active',
    initial_import_days: 7,
    last_message_id: 42,
    last_message_at: '2026-12-20T10:00:00Z',
    last_import_at: '2026-12-20T10:01:00Z',
    last_checked_at: null,
    last_error: null,
    messages_total: 10,
    jobs_total: 4,
    history_loaded: true,
    created_at: '2026-12-19T10:00:00Z',
    updated_at: '2026-12-20T10:01:00Z',
    ...overrides,
  };
}

