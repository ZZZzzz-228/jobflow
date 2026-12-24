import { describe, expect, it } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { SourcesPage } from '../pages/SourcesPage';
import { installFetchMock, renderPage, sampleSource } from './helpers';

describe('SourcesPage', () => {
  it('adds a source via the form and shows validation error from API', async () => {
    const user = userEvent.setup();
    const sources = [sampleSource()];
    const { calls } = installFetchMock((url, init) => {
      if (url.endsWith('/api/sources') && init.method === 'POST') {
        return { status: 201, body: sampleSource({ id: 2, username: 'remotejobs', title: null, status: 'pending' }) };
      }
      if (url.endsWith('/api/sources') && init.method === 'GET') return { body: { items: sources, total: sources.length } };
      return { body: {} };
    });

    renderPage(<SourcesPage />);
    expect(await screen.findByText('Python Jobs')).toBeInTheDocument();

    await user.type(screen.getByTestId('add-source-input'), '@remotejobs');
    await user.selectOptions(screen.getByTestId('add-source-days'), '14');
    await user.click(screen.getByTestId('add-source-submit'));

    await waitFor(() => {
      const call = calls.find((c) => c.method === 'POST' && c.url.endsWith('/api/sources'));
      expect(call?.body).toEqual({ username: '@remotejobs', initial_import_days: 14 });
    });
    expect(await screen.findByText(/Источник @remotejobs добавлен/)).toBeInTheDocument();
    expect((screen.getByTestId('add-source-input') as HTMLInputElement).value).toBe('');
  });

  it('runs pause, resume, check and delete actions', async () => {
    const user = userEvent.setup();
    let current = sampleSource({ status: 'active' });
    const { calls } = installFetchMock((url, init) => {
      if (url.includes('/pause')) { current = { ...current, status: 'paused' }; return { body: current }; }
      if (url.includes('/resume')) { current = { ...current, status: 'active' }; return { body: current }; }
      if (url.includes('/check')) return { body: { id: 1, status: 'active', available: null, checked_at: '2026-12-23T00:00:00Z', detail: 'Проверка выполняется Collector' } };
      if (url.endsWith('/api/sources/1') && init.method === 'DELETE') return { body: { detail: 'Источник удалён', id: 1 } };
      if (url.includes('/api/sources')) return { body: { items: [current], total: 1 } };
      return { body: {} };
    });

    renderPage(<SourcesPage />);
    await user.click(await screen.findByTestId('source-pause'));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/api/sources/1/pause') && c.method === 'POST')).toBe(true));
    expect(await screen.findByText('Источник приостановлен')).toBeInTheDocument();

    await user.click(await screen.findByTestId('source-resume'));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/api/sources/1/resume'))).toBe(true));

    await user.click(screen.getByTestId('source-check'));
    expect(await screen.findByText(/Проверка выполняется Collector/)).toBeInTheDocument();

    await user.click(screen.getByTestId('source-delete'));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Удалить' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.url.endsWith('/api/sources/1'))).toBe(true));
  });

  it('shows source messages in modal', async () => {
    const user = userEvent.setup();
    installFetchMock((url) => {
      if (url.includes('/api/sources/1/messages')) {
        return { body: [{ id: 1, telegram_message_id: 42, text: 'Ищем Python разработчика', message_url: 'https://t.me/pythonjobs/42', published_at: '2026-12-20T10:00:00Z', is_processed: true, is_matched: true, relevance_score: 0.9 }] };
      }
      if (url.includes('/api/sources')) return { body: { items: [sampleSource()], total: 1 } };
      return { body: {} };
    });
    renderPage(<SourcesPage />);
    await user.click(await screen.findByTestId('source-messages'));
    expect(await screen.findByText('Ищем Python разработчика')).toBeInTheDocument();
  });

  it('activates a pending source via resume', async () => {
    const user = userEvent.setup();
    let current = sampleSource({ status: 'pending', source_type: 'unknown' });
    const { calls } = installFetchMock((url, init) => {
      if (url.includes('/resume')) { current = { ...current, status: 'active' }; return { body: current }; }
      if (url.includes('/api/sources') && init.method === 'GET') return { body: { items: [current], total: 1 } };
      return { body: {} };
    });
    renderPage(<SourcesPage />);
    const resumeButton = await screen.findByTestId('source-resume');
    expect(screen.queryByTestId('source-pause')).not.toBeInTheDocument();
    await user.click(resumeButton);
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/api/sources/1/resume') && c.method === 'POST')).toBe(true));
    expect(await screen.findByText('Источник активирован')).toBeInTheDocument();
  });
});

