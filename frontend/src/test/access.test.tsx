import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';
import { App } from '../App';
import { AppShell } from '../components/layout/AppShell';
import { installFetchMock, makePage, renderPage } from './helpers';

const adminMe = {
  id: 1, email: 'admin@example.local', username: 'admin', role: 'admin',
  approval_status: 'approved', is_active: true, created_at: '2026-12-20T00:00:00Z',
};
const userMe = {
  id: 2, email: 'user@example.local', username: 'Иван', role: 'user',
  approval_status: 'approved', is_active: true, created_at: '2026-12-21T10:00:00Z',
};

describe('Role-based navigation and routing', () => {
  beforeEach(() => vi.stubGlobal('WebSocket', undefined));
  afterEach(() => vi.unstubAllGlobals());

  it('shows only the jobs tab for a regular user', () => {
    renderPage(<AppShell><div>Контент</div></AppShell>, { auth: { role: 'user', username: 'Иван' } });
    expect(screen.getAllByTestId('nav-jobs').length).toBeGreaterThan(0);
    expect(screen.queryByTestId('nav-dashboard')).toBeNull();
    expect(screen.queryByTestId('nav-sources')).toBeNull();
    expect(screen.queryByTestId('nav-discovery')).toBeNull();
    expect(screen.queryByTestId('nav-keywords')).toBeNull();
    expect(screen.queryByTestId('nav-analytics')).toBeNull();
    expect(screen.queryByTestId('nav-monitoring')).toBeNull();
    expect(screen.queryByTestId('nav-settings')).toBeNull();
    expect(screen.queryByTestId('nav-admin')).toBeNull();
    expect(screen.getByText('Иван')).toBeInTheDocument();
  });

  it('shows all sections and the users tab for an administrator', () => {
    renderPage(<AppShell><div>Контент</div></AppShell>, { auth: { role: 'admin', username: 'admin' } });
    for (const testId of ['nav-dashboard', 'nav-jobs', 'nav-sources', 'nav-discovery', 'nav-keywords', 'nav-analytics', 'nav-monitoring', 'nav-admin', 'nav-settings']) {
      expect(screen.getAllByTestId(testId).length).toBeGreaterThan(0);
    }
  });

  it('redirects a regular user from admin routes to the jobs page', async () => {
    const { calls } = installFetchMock((url) => {
      if (url.endsWith('/api/auth/me')) return { body: userMe };
      if (url.includes('/api/jobs')) return { body: makePage([]) };
      if (url.includes('/api/sources')) return { body: { items: [], total: 0 } };
      return { body: {} };
    });

    renderPage(<App />, { route: '/sources' });
    expect(await screen.findByTestId('jobs-empty')).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 2, name: 'Вакансии' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { level: 2, name: 'Источники' })).toBeNull();
    expect(screen.queryByTestId('nav-sources')).toBeNull();
    expect(calls.some((c) => c.url.includes('/api/admin'))).toBe(false);
  });

  it('opens the users admin page for an administrator', async () => {
    installFetchMock((url) => {
      if (url.endsWith('/api/auth/me')) return { body: adminMe };
      if (url.includes('/api/admin/users')) return { body: { items: [userMe], total: 1, pending: 0 } };
      return { body: {} };
    });

    renderPage(<App />, { route: '/admin' });
    expect(await screen.findByRole('heading', { level: 2, name: 'Пользователи' })).toBeInTheDocument();
    expect(await screen.findByText('Иван')).toBeInTheDocument();
  });
});
