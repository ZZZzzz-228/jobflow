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

    await user.click(await screen.findByTestId('jobs-next-page'));
    await waitFor(() => expect(calls.some((c) => c.url.includes('page=2'))).toBe(true));

    await user.type(screen.getByTestId('jobs-search'), 'fastapi');
    await waitFor(() => expect(calls.some((c) => c.url.includes('q=fastapi') && c.url.includes('page=1'))).toBe(true));

    await user.selectOptions(screen.getByTestId('jobs-filter-format'), 'remote');
    await user.selectOptions(screen.getByTestId('jobs-filter-currency'), 'USD');
    await user.type(screen.getByTestId('jobs-filter-salary-min'), '1000');
    await user.click(screen.getByTestId('jobs-filter-only-new'));
    await user.click(screen.getByTestId('jobs-filter-favorites'));

    await user.click(screen.getByText('По дате', { selector: 'summary' }));
    await user.click(screen.getByTestId('sort-salary_axis_usd'));
    await waitFor(() => expect(calls.some((c) => c.url.includes('sort=salary_axis_usd') && c.url.includes('order=desc'))).toBe(true));
    await user.click(screen.getByText('По зарплате', { selector: 'summary' }));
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

  it('links to an employer, falls back to the post and handles a missing contact', async () => {
    const user = userEvent.setup();
    const jobs = [
      sampleJob(),
      sampleJob({ id: 2, contact: null, telegram_username: 'pythonjobs' }),
      sampleJob({ id: 3, contact: null, telegram_username: null, original_url: null }),
    ];
    installFetchMock(url => {
      if (url.endsWith('/api/jobs/1')) return { body: jobs[0] };
      if (url.includes('/api/jobs?')) return { body: makePage(jobs) };
      return { body: { items: [], total: 0 } };
    });
    renderPage(<JobsPage />);
    const [direct, fallback, noContact] = await screen.findAllByTestId('job-row');
    expect(within(direct).getByRole('link', { name: 'Откликнуться' })).toHaveAttribute('href', 'https://t.me/hr_python');
    expect(within(fallback).getByTestId('job-apply')).toHaveAttribute('href', 'https://t.me/pythonjobs/42');
    expect(within(noContact).queryByTestId('job-apply')).toBeNull();
    expect(within(noContact).getByText('Контакты не указаны')).toBeInTheDocument();
    expect(screen.queryByText('Подробнее')).toBeNull();
    await user.click(within(direct).getByTestId('job-salary'));
    const modal = await screen.findByTestId('job-detail-modal');
    expect(await within(modal).findByTestId('job-apply')).toHaveAttribute('href', 'https://t.me/hr_python');
  });

  it('keeps reply actions separate from opening the card and filters history', async () => {
    const user = userEvent.setup();
    let opened = false;
    let applied = false;
    const { calls } = installFetchMock((url, init) => {
      if (url.includes('/activity/') && init.method === 'POST') {
        if (url.endsWith('opened')) opened = true;
        else applied = url.endsWith('applied');
        return { body: {} };
      }
      if (url.includes('/api/jobs?')) return { body: makePage([sampleJob({
        opened_at: opened ? '2026-12-20T12:00:00Z' : null,
        applied_at: applied ? '2026-12-20T13:00:00Z' : null,
      })]) };
      return { body: { items: [], total: 0 } };
    });
    renderPage(<JobsPage />);
    const reply = await screen.findByTestId('job-apply');
    reply.addEventListener('click', event => event.preventDefault());
    await user.click(reply);
    await user.click(await screen.findByRole('button', { name: 'Отметить отклик' }));
    await user.click(await screen.findByRole('button', { name: 'Убрать отметку об отклике' }));
    expect(screen.queryByTestId('job-detail-modal')).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Отклики' }));
    await user.click(screen.getByRole('button', { name: 'Только переходы' }));
    await waitFor(() => expect(calls.some(c => c.url.includes('responses=opened'))).toBe(true));
    expect(calls.filter(c => c.url.includes('/activity/')).map(c => c.url.split('/').pop())).toEqual(['opened','applied','undo']);
  });

  it('lets a regular user hide, undo and restore a job without deleting it', async () => {
    const user = userEvent.setup();
    let hidden = false;
    const { calls } = installFetchMock((url, init) => {
      if (url.endsWith('/api/jobs/1/hidden')) {
        hidden = init.method === 'POST';
        return { body: { hidden } };
      }
      if (url.includes('/api/jobs?')) {
        return { body: makePage(hidden === url.includes('only_hidden=true') ? [sampleJob()] : []) };
      }
      return { body: { items: [], total: 0 } };
    });
    renderPage(<JobsPage />, { auth: { role: 'user' } });
    await user.click(await screen.findByRole('button', { name: 'Скрыть вакансию' }));
    await screen.findByTestId('jobs-empty');
    await user.click(screen.getByRole('button', { name: 'Вернуть' }));
    await user.click(await screen.findByRole('button', { name: 'Скрыть вакансию' }));
    await screen.findByTestId('jobs-empty');
    await user.click(screen.getByTestId('jobs-filter-hidden'));
    expect(screen.getByTestId('jobs-filter-hidden')).toBeChecked();
    await user.click(await screen.findByRole('button', { name: 'Вернуть в ленту' }));
    await screen.findByTestId('jobs-empty');
    await user.click(screen.getByRole('button', { name: 'Все вакансии' }));
    expect(await screen.findByTestId('job-row')).toHaveTextContent('Python Developer');
    expect(calls.filter(c => c.url.endsWith('/api/jobs/1/hidden')).map(c => c.method)).toEqual(['POST', 'DELETE', 'POST', 'DELETE']);
    expect(calls.some(c => c.method === 'DELETE' && c.url.endsWith('/api/jobs/1'))).toBe(false);
  });

  it('keeps status and new-only consistent and clears pending searches', async () => {
    const user = userEvent.setup();
    installFetchMock(() => ({ body: makePage([]) }));
    renderPage(<JobsPage />);
    const status = screen.getByTestId('jobs-filter-status');
    const onlyNew = screen.getByTestId('jobs-filter-only-new');
    await user.selectOptions(status, 'archived');
    await user.click(onlyNew);
    expect(status).toHaveValue('');
    await user.selectOptions(status, 'viewed');
    expect(onlyNew).not.toBeChecked();
    await user.type(screen.getByTestId('jobs-search'), 'python');
    await user.click(screen.getByTestId('jobs-reset-filters'));
    expect(status).toHaveValue('');
    expect(screen.getByTestId('jobs-search')).toHaveValue('');
    expect(screen.queryByTestId('jobs-reset-filters')).toBeNull();
  });

  it('keeps favorites without bulk selection, export, notification or remote shortcuts', async () => {
    const user = userEvent.setup();
    const { calls } = installFetchMock((url, init) => {
      if (url.includes('/api/jobs/1/favorite') && init.method === 'POST') return { body: sampleJob({ id: 1, is_favorite: true }) };
      if (url.includes('/api/jobs')) return { body: makePage([sampleJob({ id: 1 }), sampleJob({ id: 2, title: 'Backend Engineer' })]) };
      if (url.includes('/api/sources')) return { body: { items: [], total: 0 } };
      return { body: {} };
    });

    renderPage(<JobsPage />, { auth: { role: 'admin' } });
    await screen.findAllByTestId('job-row');

    await user.click(screen.getAllByTestId('job-favorite')[0]);
    expect(screen.queryByTestId('job-detail-modal')).toBeNull();
    await waitFor(() => expect(calls.some((c) => c.url.includes('/api/jobs/1/favorite') && c.method === 'POST')).toBe(true));

    expect(screen.queryByTestId('jobs-select-all')).toBeNull();
    expect(screen.queryByTestId('job-select')).toBeNull();
    expect(screen.queryByTestId('jobs-bulk-delete')).toBeNull();
    expect(screen.queryByTestId('jobs-export')).toBeNull();
    expect(screen.queryByRole('button', { name: /уведомления/i })).toBeNull();
    const chips = screen.getByRole('group', { name: 'Быстрые фильтры' });
    expect(within(chips).queryByText('Удалённая работа')).toBeNull();
    expect(within(chips).queryByText('Для вас')).toBeNull();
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

    await user.click(row);
    const modal = await screen.findByTestId('job-detail-modal');
    expect(within(modal).getByText('Python Developer')).toBeInTheDocument();
    expect(within(modal).queryByTestId('job-detail-edit')).toBeNull();
    expect(within(modal).queryByTestId('job-detail-delete')).toBeNull();
    expect(within(modal).getAllByRole('button', { name: 'Закрыть' }).length).toBeGreaterThan(0);
  });
});

