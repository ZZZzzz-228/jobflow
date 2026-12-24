import { describe, expect, it } from 'vitest';
import { screen } from '@testing-library/react';
import { DashboardPage } from '../pages/DashboardPage';
import { AnalyticsPage } from '../pages/AnalyticsPage';
import { installFetchMock, makePage, renderPage, sampleJob } from './helpers';

const stats = {
  total_jobs: 120, new_jobs: 18, unique_jobs_count: 95, duplicates_count: 25, jobs_today: 6,
  sources_total: 8, sources_active: 5, active_parsers: 1, days: 14, generated_at: '2026-12-23T10:00:00Z',
  jobs_by_day: [{ date: '2026-12-22', count: 4 }, { date: '2026-12-23', count: 6 }],
  top_professions: [{ profession: 'developer', count: 40 }, { profession: 'designer', count: 12 }],
  salary_distribution: [{ bucket: 'unknown', bucket_label: 'Не указана', count: 3 }, { bucket: '1000_2000', bucket_label: '$1000–2000', count: 9 }],
  source_activity: [{ source_id: 1, username: 'pythonjobs', title: 'Python Jobs', status: 'active', messages_total: 50, jobs_total: 20, last_message_at: '2026-12-23T09:00:00Z' }],
  new_publications: 7, publications_total: 150,
};

describe('Dashboard and Analytics', () => {
  it('renders dashboard metrics from API', async () => {
    installFetchMock((url) => {
      if (url.includes('/api/statistics/dashboard')) return { body: { ...stats, days: 14 } };
      if (url.includes('/api/jobs')) return { body: makePage([sampleJob()]) };
      return { body: {} };
    });
    renderPage(<DashboardPage />);
    expect(await screen.findByTestId('stat-total-jobs')).toHaveTextContent('120');
    expect(screen.getByTestId('stat-new-jobs')).toHaveTextContent('18');
    expect(screen.getByTestId('stat-sources')).toHaveTextContent('8');
    expect(screen.getByTestId('stat-active-parsers')).toHaveTextContent('1');
    expect((await screen.findAllByText('Python Developer')).length).toBeGreaterThan(0);
    expect(screen.getByText('Разработчик')).toBeInTheDocument();
  });

  it('renders analytics with chosen period and distribution', async () => {
    const { calls } = installFetchMock((url) => {
      if (url.includes('/api/statistics')) return { body: stats };
      return { body: {} };
    });
    renderPage(<AnalyticsPage />);
    expect(await screen.findByTestId('analytics-total-jobs')).toHaveTextContent('120');
    expect(screen.getAllByTestId('salary-bucket')).toHaveLength(2);
    expect(screen.getByText('Разработчик')).toBeInTheDocument();
    expect(calls.some((c) => c.url.includes('/api/statistics?days=30'))).toBe(true);
  });
});

