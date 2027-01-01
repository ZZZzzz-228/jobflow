import { describe, expect, it } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AdminUsersPage } from '../pages/AdminUsersPage';
import { installFetchMock, renderPage } from './helpers';

const adminUser = {
  id: 1, email: 'admin@example.local', username: 'admin', role: 'admin',
  approval_status: 'approved', is_active: true, created_at: '2026-12-20T00:00:00Z',
};
const pendingUser = {
  id: 2, email: 'ivan@example.local', username: 'Иван', role: 'user',
  approval_status: 'pending', is_active: true, created_at: '2026-12-21T10:00:00Z',
};
const approvedUser = {
  id: 3, email: 'anna@example.local', username: 'Анна', role: 'user',
  approval_status: 'approved', is_active: true, created_at: '2026-12-20T09:00:00Z',
};
const rejectedUser = {
  id: 4, email: 'spam@example.local', username: '', role: 'user',
  approval_status: 'rejected', is_active: false, created_at: '2026-12-20T08:00:00Z',
};

describe('AdminUsersPage', () => {
  it('lists users with approval statuses and available actions', async () => {
    installFetchMock((url) => {
      if (url.includes('/api/admin/users')) {
        return { body: { items: [pendingUser, adminUser, approvedUser, rejectedUser], total: 4, pending: 1 } };
      }
      return { body: {} };
    });

    renderPage(<AdminUsersPage />, { auth: { role: 'admin' } });
    expect(await screen.findByText('Иван')).toBeInTheDocument();
    expect(screen.getByTestId('admin-pending-count')).toHaveTextContent('1');
    const rows = screen.getAllByTestId('admin-user-row');
    expect(rows).toHaveLength(4);

    expect(within(rows[0]).getByTestId('admin-user-status')).toHaveTextContent('Почта не подтверждена');
    expect(within(rows[0]).queryByTestId('admin-approve-2')).toBeNull();
    expect(within(rows[0]).getByTestId('admin-reject-2')).toBeInTheDocument();
    expect(within(rows[1]).getByText('Администратор')).toBeInTheDocument();
    expect(within(rows[1]).queryByTestId(/admin-approve/)).toBeNull();
    expect(within(rows[1]).queryByTestId(/admin-reject/)).toBeNull();
    expect(within(rows[2]).queryByTestId('admin-approve-3')).toBeNull();
    expect(within(rows[2]).getByTestId('admin-reject-3')).toBeInTheDocument();
    expect(within(rows[3]).getByText('Заблокирован')).toBeInTheDocument();
    expect(within(rows[3]).getByTestId('admin-approve-4')).toHaveTextContent('Восстановить доступ');
    expect(within(rows[3]).queryByTestId('admin-reject-4')).toBeNull();
  });

  it('restores access and refreshes the list', async () => {
    const user = userEvent.setup();
    let items = [{ ...pendingUser, approval_status: 'rejected' }];
    const { calls } = installFetchMock((url, init) => {
      if (url.endsWith('/api/admin/users/2/approve') && init.method === 'POST') {
        items = [{ ...pendingUser, approval_status: 'approved' }];
        return { body: { ...pendingUser, approval_status: 'approved', is_active: true } };
      }
      if (url.includes('/api/admin/users')) return { body: { items, total: items.length, pending: 0 } };
      return { body: {} };
    });

    renderPage(<AdminUsersPage />, { auth: { role: 'admin' } });
    await user.click(await screen.findByTestId('admin-approve-2'));

    expect(await screen.findByTestId('admin-notice')).toHaveTextContent('Доступ для Иван восстановлен');
    await waitFor(() => expect(screen.queryByTestId('admin-approve-2')).toBeNull());
    expect(screen.getByTestId('admin-user-status')).toHaveTextContent('Активен');
    expect(calls.some((c) => c.method === 'POST' && c.url.endsWith('/api/admin/users/2/approve'))).toBe(true);
  });

  it('rejects an approved user and shows the updated status', async () => {
    const user = userEvent.setup();
    let items = [approvedUser];
    installFetchMock((url, init) => {
      if (url.endsWith('/api/admin/users/3/reject') && init.method === 'POST') {
        items = [{ ...approvedUser, approval_status: 'rejected', is_active: false }];
        return { body: items[0] };
      }
      if (url.includes('/api/admin/users')) return { body: { items, total: items.length, pending: 0 } };
      return { body: {} };
    });

    renderPage(<AdminUsersPage />, { auth: { role: 'admin' } });
    await user.click(await screen.findByTestId('admin-reject-3'));

    expect(await screen.findByTestId('admin-notice')).toHaveTextContent('Доступ для Анна закрыт');
    await waitFor(() => expect(screen.getByTestId('admin-user-status')).toHaveTextContent('Заблокирован'));
    expect(screen.getByTestId('admin-approve-3')).toHaveTextContent('Восстановить доступ');
  });

  it('filters by status and shows an empty state', async () => {
    const user = userEvent.setup();
    const { calls } = installFetchMock((url) => {
      if (url.includes('status=pending')) return { body: { items: [], total: 0, pending: 0 } };
      if (url.includes('/api/admin/users')) return { body: { items: [approvedUser], total: 1, pending: 0 } };
      return { body: {} };
    });

    renderPage(<AdminUsersPage />, { auth: { role: 'admin' } });
    expect(await screen.findByText('Анна')).toBeInTheDocument();
    await user.click(screen.getByTestId('admin-filter-pending'));
    expect(await screen.findByTestId('admin-empty')).toHaveTextContent('Пользователей нет');
    expect(calls.some((c) => c.url.includes('/api/admin/users?status=pending'))).toBe(true);
  });

  it('shows API errors', async () => {
    installFetchMock(() => ({ status: 500, body: { detail: 'Сервер недоступен' } }));
    renderPage(<AdminUsersPage />, { auth: { role: 'admin' } });
    expect((await screen.findAllByText('Сервер недоступен')).length).toBeGreaterThan(0);
  });
});
