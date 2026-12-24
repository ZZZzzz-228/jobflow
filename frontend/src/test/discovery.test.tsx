import { describe, expect, it } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { DiscoveryPage } from '../pages/DiscoveryPage';
import { installFetchMock, renderPage } from './helpers';

const candidate = (overrides: Record<string, unknown> = {}) => ({
  id: 1, username: 'pythonjobs', title: 'Python Jobs', link: 'https://t.me/pythonjobs', community_type: 'channel', description: 'Вакансии Python', inferred_topic: 'python', matched_query: 'Работа Python', origin: 'catalog', origin_url: null, participants_count: 1200, telegram_chat_id: null, status: 'new', validation_error: null, discovered_at: '2026-12-20T10:00:00Z', last_checked_at: null, created_at: '2026-12-20T10:00:00Z', ...overrides,
});

describe('DiscoveryPage', () => {
  it('creates and runs a search query, shows search result', async () => {
    const user = userEvent.setup();
    const { calls } = installFetchMock((url, init) => {
      if (url.endsWith('/api/discovery/queries') && init.method === 'POST') return { status: 201, body: { id: 5, query: 'Работа Python', is_active: true, last_run_at: null, last_status: null, last_error: null, results_count: 0, created_at: '2026-12-20T00:00:00Z', updated_at: '2026-12-20T00:00:00Z' } };
      if (url.endsWith('/api/discovery/queries/5/run')) return { body: { query: 'Работа Python', query_id: 5, discovered: 3, updated: 1, candidates: [candidate()], status: 'success', error: null } };
      if (url.includes('/api/discovery/search')) return { body: { query: 'Freelance jobs', query_id: null, discovered: 2, updated: 0, candidates: [], status: 'success', error: null } };
      if (url.includes('/api/discovery/queries')) return { body: [{ id: 5, query: 'Работа Python', is_active: true, last_run_at: null, last_status: null, last_error: null, results_count: 3, created_at: '2026-12-20T00:00:00Z', updated_at: '2026-12-20T00:00:00Z' }] };
      if (url.includes('/api/discovery')) return { body: { items: [candidate()], total: 1, page: 1, page_size: 20, pages: 1 } };
      return { body: {} };
    });

    renderPage(<DiscoveryPage />);
    expect((await screen.findAllByText('Работа Python')).length).toBeGreaterThan(0);
    await user.type(screen.getByTestId('discovery-query-input'), 'Работа Python');
    await user.click(screen.getByTestId('discovery-query-add'));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.url.endsWith('/api/discovery/queries'))).toBe(true));

    await user.click((await screen.findAllByTestId('discovery-query-run'))[0]);
    expect(await screen.findByTestId('discovery-notice')).toHaveTextContent('найдено 3');
    expect(screen.getByText(/обновлено 1/)).toBeInTheDocument();

    await user.type(screen.getByTestId('discovery-search-input'), 'Freelance jobs');
    await user.click(screen.getByTestId('discovery-search-submit'));
    expect(await screen.findByTestId('discovery-search-result')).toHaveTextContent('Найдено: 2');
  });

  it('approves, verifies and rejects candidates', async () => {
    const user = userEvent.setup();
    const { calls } = installFetchMock((url, init) => {
      if (url.endsWith('/approve') && init.method === 'POST') return { body: candidate({ status: 'added' }) };
      if (url.endsWith('/verify') && init.method === 'POST') return { body: { id: 1, username: 'pythonjobs', status: 'verified', available: true, detail: 'Сообщество доступно', title: 'Python Jobs', participants_count: 1200, community_type: 'channel' } };
      if (url.endsWith('/reject') && init.method === 'POST') return { body: candidate({ status: 'rejected' }) };
      if (url.includes('/api/discovery/queries')) return { body: [] };
      if (url.includes('/api/discovery')) return { body: { items: [candidate(), candidate({ id: 2, username: 'addedjobs', status: 'added' })], total: 2, page: 1, page_size: 20, pages: 1 } };
      return { body: {} };
    });

    renderPage(<DiscoveryPage />);
    const table = await screen.findByTestId('discovery-table');
    await waitFor(() => expect(within(table).getAllByTestId('discovery-row')).toHaveLength(2));
    const firstRow = within(table).getAllByTestId('discovery-row')[0];
    expect(within(firstRow).getByTestId('discovery-approve')).toBeEnabled();

    await user.click(within(firstRow).getByTestId('discovery-verify'));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/candidates/1/verify'))).toBe(true));
    expect(await screen.findByTestId('discovery-notice')).toHaveTextContent('Сообщество доступно');

    await user.click(within(firstRow).getByTestId('discovery-approve'));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/candidates/1/approve'))).toBe(true));
    expect(await screen.findByTestId('discovery-notice')).toHaveTextContent('добавлен в активные источники');

    await user.click(within(firstRow).getByTestId('discovery-reject'));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/candidates/1/reject'))).toBe(true));
  });

  it('shows engine error from run query', async () => {
    const user = userEvent.setup();
    installFetchMock((url) => {
      if (url.endsWith('/queries/5/run')) return { body: { query: 'Работа Python', query_id: 5, discovered: 0, updated: 0, candidates: [], status: 'error', error: 'Каталоги недоступны' } };
      if (url.includes('/api/discovery/queries')) return { body: [{ id: 5, query: 'Работа Python', is_active: true, last_run_at: null, last_status: null, last_error: null, results_count: 0, created_at: '2026-12-20T00:00:00Z', updated_at: '2026-12-20T00:00:00Z' }] };
      if (url.includes('/api/discovery')) return { body: { items: [], total: 0, page: 1, page_size: 20, pages: 1 } };
      return { body: {} };
    });
    renderPage(<DiscoveryPage />);
    await user.click(await screen.findByTestId('discovery-query-run'));
    expect(await screen.findByTestId('discovery-notice')).toHaveTextContent('Каталоги недоступны');
  });
});

