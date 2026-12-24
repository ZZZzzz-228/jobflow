import { describe, expect, it } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { JobsPage } from '../pages/JobsPage';
import { installFetchMock, makePage, renderPage, sampleJob } from './helpers';

describe('JobsPage', () => {
  it('renders server-paginated jobs with original links', async () => {
    const { calls } = installFetchMock((url) => {
      if (url.includes('/api/jobs')) {
        return {
          body: makePage([
            sampleJob({ id: 1, title: 'Python Developer' }),
            sampleJob({ id: 2, title: 'UX Designer', profession: 'designer', is_favorite: true, source_usernames: ['designjobs'], original_url: 'https://t.me/designjobs/7' }),
          ]),
        };
      }
      if (url.includes('/api/sources')) return { body: { items: [], total: 0 } };
      return { body: {} };
    });

    renderPage(<JobsPage />);
    const table = await screen.findByTestId('jobs-table');
    await waitFor(() => expect(within(table).getAllByTestId('job-row')).toHaveLength(2));
    expect(screen.getByText('Python Developer')).toBeInTheDocument();
    expect(screen.getByText('UX Designer')).toBeInTheDocument();
    const links = within(table).getAllByTestId('job-original-link');
    expect(links[0]).toHaveAttribute('href', 'https://t.me/pythonjobs/42');
    expect(links[0]).toHaveAttribute('target', '_blank');
    expect(calls.some((c) => c.url.includes('/api/jobs?') && c.url.includes('page=1') && c.url.includes('page_size=20'))).toBe(true);
  });

  it('sends search, filters and sorting to the backend and resets pagination', async () => {
    const user = userEvent.setup();
    const { calls } = installFetchMock((url) => {
      if (url.includes('/api/jobs')) {
        const page = Number(new URL(url, 'http://localhost').searchParams.get('page') || 1);
        return { body: makePage([sampleJob({ id: page })], { total: 45, page, page_size: 20, pages: 3 }) };
      }
      if (url.includes('/api/sources')) return { body: { items: [{ ...sampleJob(), id: 7, username: 'pythonjobs', status: 'active', title: 'Python Jobs' }], total: 1 } };
      return { body: {} };
    });

    renderPage(<JobsPage />);
    await screen.findByTestId('jobs-table');

    await user.click(screen.getByTestId('jobs-next-page'));
    await waitFor(() => expect(calls.some((c) => c.url.includes('page=2'))).toBe(true));

    await user.type(screen.getByTestId('jobs-search'), 'fastapi');
    await waitFor(() => expect(calls.some((c) => c.url.includes('q=fastapi') && c.url.includes('page=1'))).toBe(true));

    await user.selectOptions(screen.getByTestId('jobs-filter-format'), 'remote');
    await user.selectOptions(screen.getByTestId('jobs-filter-currency'), 'USD');
    await user.type(screen.getByTestId('jobs-filter-salary-min'), '1000');
    await user.click(screen.getByTestId('jobs-filter-only-new'));
    await user.click(screen.getByTestId('jobs-filter-favorites'));

    await user.click(screen.getByTestId('sort-salary_axis_usd'));
    await waitFor(() => expect(calls.some((c) => c.url.includes('sort=salary_axis_usd') && c.url.includes('order=desc'))).toBe(true));
    await user.click(screen.getByTestId('sort-salary_axis_usd'));
    await waitFor(() => expect(calls.some((c) => c.url.includes('sort=salary_axis_usd') && c.url.includes('order=asc'))).toBe(true));

    const last = calls[calls.length - 1].url;
    expect(last).toContain('work_format=remote');
    expect(last).toContain('currency=USD');
    expect(last).toContain('salary_min=1000');
    expect(last).toContain('only_new=true');
    expect(last).toContain('only_favorites=true');
    expect(last).toContain('sort=salary_axis_usd');
  });

  it('supports row selection, bulk delete and favorites', async () => {
    const user = userEvent.setup();
    const { calls } = installFetchMock((url, init) => {
      if (url.includes('/api/jobs/bulk-delete')) return { body: { deleted: 2, ids: [1, 2] } };
      if (url.includes('/api/jobs/1/favorite') && init.method === 'POST') return { body: sampleJob({ id: 1, is_favorite: true }) };
      if (url.includes('/api/jobs')) return { body: makePage([sampleJob({ id: 1 }), sampleJob({ id: 2, title: 'Backend Engineer' })]) };
      if (url.includes('/api/sources')) return { body: { items: [], total: 0 } };
      return { body: {} };
    });

    renderPage(<JobsPage />, { auth: { role: 'admin' } });
    await screen.findAllByTestId('job-row');

    await user.click(screen.getAllByTestId('job-favorite')[0]);
    await waitFor(() => expect(calls.some((c) => c.url.includes('/api/jobs/1/favorite') && c.method === 'POST')).toBe(true));

    await user.click(screen.getByTestId('jobs-select-all'));
    expect(screen.getByTestId('jobs-bulk-delete')).toBeEnabled();
    await user.click(screen.getByTestId('jobs-bulk-delete'));
    await user.click(await screen.findByRole('button', { name: 'Удалить' }));
    await waitFor(() => {
      const call = calls.find((c) => c.url.includes('/api/jobs/bulk-delete'));
      expect(call?.method).toBe('POST');
      expect(call?.body).toEqual({ ids: [1, 2] });
    });
    expect(await screen.findByText(/Удалено вакансий: 2/)).toBeInTheDocument();
  });

  it('shows empty state and server error', async () => {
    installFetchMock((url) => {
      if (url.includes('/api/jobs')) return { body: makePage([]) };
      return { body: { items: [], total: 0 } };
    });
    const first = renderPage(<JobsPage />);
    expect(await screen.findByTestId('jobs-empty')).toBeInTheDocument();
    first.unmount();

    installFetchMock((url) => {
      if (url.includes('/api/jobs')) return { status: 500, body: { detail: 'База данных недоступна' } };
      return { body: { items: [], total: 0 } };
    });
    renderPage(<JobsPage />);
    expect((await screen.findAllByText('База данных недоступна')).length).toBeGreaterThan(0);
  });

  it('opens job detail modal with publications and saves changes', async () => {
    const user = userEvent.setup();
    const detail = sampleJob({
      description: '#Менеджер_по_подбору_персонала\n\nОбязанности:\n• Искать кандидатов\n• Проводить интервью\n\nТребования:\nОпыт работы',
      publications: [
        { id: 10, source_id: 1, source_username: 'pythonjobs', source_title: 'Python Jobs', telegram_chat_id: -1001, telegram_message_id: 42, message_url: 'https://t.me/pythonjobs/42', published_at: '2026-12-20T10:00:00Z', original_text: 'Ищем Python разработчика', is_primary: true, similarity: 1 },
        { id: 11, source_id: 2, source_username: 'remotejobs', source_title: 'Remote', telegram_chat_id: -1002, telegram_message_id: 13, message_url: 'https://t.me/remotejobs/13', published_at: '2026-12-20T11:00:00Z', original_text: 'Дубль', is_primary: false, similarity: 0.93 },
      ],
    });
    const { calls } = installFetchMock((url, init) => {
      if (url.includes('/api/jobs/1') && init.method === 'PATCH') return { body: sampleJob({ status: 'relevant' }) };
      if (url.includes('/api/jobs/1')) return { body: detail };
      if (url.includes('/api/jobs')) return { body: makePage([sampleJob()]) };
      if (url.includes('/api/sources')) return { body: { items: [], total: 0 } };
      return { body: {} };
    });

    renderPage(<JobsPage />, { auth: { role: 'admin' } });
    await user.click(await screen.findByTestId('job-title'));
    expect(await screen.findByTestId('job-detail-modal')).toBeInTheDocument();
    expect(await screen.findByText('Публикации (2)')).toBeInTheDocument();
    expect(screen.getByText('@remotejobs')).toBeInTheDocument();
    expect(screen.getByText('Обязанности')).toBeInTheDocument();
    expect(screen.getByText('Искать кандидатов')).toBeInTheDocument();
    expect(screen.queryByText('#Менеджер_по_подбору_персонала')).not.toBeInTheDocument();

    expect(screen.queryByTestId('job-detail-description')).toBeNull();
    expect(screen.getByText('Искать кандидатов').tagName).toBe('LI');
    await user.click(screen.getByTestId('job-detail-edit'));
    await user.selectOptions(screen.getByTestId('job-detail-status'), 'relevant');
    await user.click(screen.getByTestId('job-detail-save'));
    await waitFor(() => {
      const patch = calls.find((c) => c.method === 'PATCH' && c.url.includes('/api/jobs/1'));
      expect(patch?.body).toMatchObject({ status: 'relevant' });
    });
    await screen.findByText('Изменения сохранены');
    await user.click(screen.getByTestId('job-detail-delete'));
    const confirm = await screen.findByRole('dialog', {name:'Удалить вакансию?'});
    await user.click(within(confirm).getByRole('button', {name:'Удалить'}));
    await waitFor(() => expect(screen.queryByTestId('job-detail-modal')).toBeNull());
    expect(calls.some(c => c.method === 'DELETE' && c.url.endsWith('/api/jobs/1'))).toBe(true);
  });

  it('shows a clean salary with period, green keyword badges and a heart favorite', async () => {
    const job = sampleJob({
      title: '[**Менеджер по продажам**](https://t.me/x/1)',
      salary_raw: '**Зарплата:** 47 900 руб.',
      salary_min: 47900,
      salary_max: 47900,
      salary_currency: 'RUB',
      salary_period: null,
      matched_keywords: ['продажи', 'b2b'],
    });
    installFetchMock((url) => {
      if (url.includes('/api/jobs/1')) return { body: job };
      if (url.includes('/api/jobs')) return { body: makePage([job]) };
      if (url.includes('/api/sources')) return { body: { items: [], total: 0 } };
      return { body: {} };
    });

    renderPage(<JobsPage />);
    const row = await screen.findByTestId('job-row');
    const title = within(row).getByTestId('job-title');
    expect(title.textContent).toBe('Менеджер по продажам');
    expect(title.textContent).not.toContain('**');

    const salary = within(row).getByTestId('job-salary');
    expect(salary).toHaveTextContent('47 900 ₽');
    expect(salary).toHaveTextContent('за месяц');
    expect(salary.textContent).not.toContain('**');

    const keyword = within(row).getByText('продажи');
    expect(keyword.className).toContain('bg-emerald-700');
    expect(keyword.className).not.toContain('bg-accent');
    expect(within(row).getByTestId('job-favorite').querySelector('.lucide-heart')).not.toBeNull();
  });

  it('keeps viewing and favorites for regular users and hides management controls', async () => {
    const user = userEvent.setup();
    const job = sampleJob({ id: 5, title: 'Python Developer' });
    installFetchMock((url, init) => {
      if (url.includes('/api/jobs/5') && init.method === 'GET') return { body: { ...job, publications: [] } };
      if (url.includes('/api/jobs')) return { body: makePage([job]) };
      if (url.includes('/api/sources')) return { body: { items: [], total: 0 } };
      return { body: {} };
    });

    renderPage(<JobsPage />, { auth: { role: 'user', username: 'Иван' } });
    const row = await screen.findByTestId('job-row');
    expect(within(row).getByTestId('job-favorite')).toBeInTheDocument();
    expect(screen.queryByTestId('jobs-bulk-delete')).toBeNull();
    expect(screen.queryByTestId('jobs-select-all')).toBeNull();
    expect(within(row).queryByTestId('job-select')).toBeNull();

    await user.click(within(row).getByTestId('job-open-details'));
    const modal = await screen.findByTestId('job-detail-modal');
    expect(within(modal).getByText('Python Developer')).toBeInTheDocument();
    expect(within(modal).queryByTestId('job-detail-edit')).toBeNull();
    expect(within(modal).queryByTestId('job-detail-delete')).toBeNull();
    expect(within(modal).getAllByRole('button', { name: 'Закрыть' }).length).toBeGreaterThan(0);
  });
});

