import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Clock3, RefreshCw, UserCheck, UserX, Users } from 'lucide-react';
import { api, type User } from '../lib/api';
import { Badge, Button, Card, EmptyState, ErrorBanner, PageHeader, Skeleton, StatCard } from '../components/ui';
import { formatDate } from '../lib/format';

type StatusFilter = '' | 'pending' | 'approved' | 'rejected';

const FILTERS: { value: StatusFilter; label: string }[] = [
  { value: '', label: 'Все' },
  { value: 'pending', label: 'Ожидают' },
  { value: 'approved', label: 'Одобрены' },
  { value: 'rejected', label: 'Отклонены' },
];

const STATUS_LABELS: Record<string, string> = {
  pending: 'Ожидает одобрения',
  approved: 'Одобрен',
  rejected: 'Отклонён',
};

function statusTone(status: string): 'ok' | 'danger' | 'warn' {
  if (status === 'approved') return 'ok';
  if (status === 'rejected') return 'danger';
  return 'warn';
}

function statusLabelFor(user: User): string {
  const status = user.approval_status || 'approved';
  return STATUS_LABELS[status] ?? status;
}

export function AdminUsersPage() {
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState<StatusFilter>('');
  const [notice, setNotice] = useState<string | null>(null);

  const params = { status: filter || undefined };
  const usersQuery = useQuery({
    queryKey: ['admin', 'users', params],
    queryFn: () => api.admin.users(params),
    retry: false,
  });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ['admin', 'users'] });
  };

  const decide = useMutation({
    mutationFn: ({ id, action }: { id: number; action: 'approve' | 'reject' }) =>
      action === 'approve' ? api.admin.approve(id) : api.admin.reject(id),
    onSuccess: (updated, variables) => {
      const name = updated.username || updated.email;
      setNotice(variables.action === 'approve' ? `Доступ для ${name} одобрен` : `Доступ для ${name} отклонён`);
      refresh();
    },
  });

  const items = usersQuery.data?.items ?? [];
  const pending = usersQuery.data?.pending ?? 0;
  const total = usersQuery.data?.total ?? 0;

  return (
    <div>
      <PageHeader
        title="Пользователи"
        description="Одобряйте регистрации и управляйте доступом к сайту. Без одобрения администратора войти нельзя."
        actions={
          <Button variant="outline" size="sm" onClick={refresh} data-testid="admin-refresh">
            <RefreshCw size={14} /> Обновить
          </Button>
        }
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:max-w-2xl">
        <StatCard
          label="Ожидают одобрения"
          value={pending}
          hint={pending > 0 ? 'Новые заявки на доступ' : 'Новых заявок нет'}
          icon={<Clock3 />}
          testId="admin-pending-count"
        />
        <StatCard
          label={filter ? 'В выборке' : 'Всего пользователей'}
          value={total}
          icon={<Users />}
          testId="admin-total-count"
        />
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-2" role="group" aria-label="Фильтр по статусу">
        {FILTERS.map((item) => (
          <Button
            key={item.value}
            size="sm"
            variant={filter === item.value ? 'primary' : 'outline'}
            data-testid={`admin-filter-${item.value || 'all'}`}
            onClick={() => setFilter(item.value)}
          >
            {item.label}
            {item.value === 'pending' && pending > 0 && (
              <span className="tnum rounded-full bg-warn/20 px-1.5 text-[11px] font-semibold">{pending}</span>
            )}
          </Button>
        ))}
      </div>

      {notice && (
        <div role="status" data-testid="admin-notice" className="enter mb-3 rounded-md border border-ok/40 bg-ok/10 px-3 py-2 text-sm text-ok">
          {notice}
        </div>
      )}
      {decide.error && <div className="mb-3"><ErrorBanner message={(decide.error as Error).message} /></div>}
      {usersQuery.error && (
        <div className="mb-3">
          <ErrorBanner message={(usersQuery.error as Error).message} onRetry={() => void usersQuery.refetch()} />
        </div>
      )}
      {usersQuery.isLoading && (
        <div className="space-y-3">
          {[0, 1, 2].map((i) => <Skeleton key={i} className="h-24" />)}
        </div>
      )}
      {!usersQuery.isLoading && !usersQuery.error && items.length === 0 && (
        <Card>
          <EmptyState
            testId="admin-empty"
            title={filter === 'pending' ? 'Новых заявок нет' : 'Пользователей нет'}
            description={filter === 'pending' ? 'Когда кто-то зарегистрируется, заявка появится здесь.' : 'В выбранном списке пока пусто.'}
          />
        </Card>
      )}

      <div data-testid="admin-users" className="space-y-3">
        {items.map((item, index) => {
          const status = item.approval_status || 'approved';
          const isAdminUser = item.role === 'admin';
          const name = item.username || item.email;
          const busy = decide.isPending && decide.variables?.id === item.id;
          return (
            <Card
              key={item.id}
              data-testid="admin-user-row"
              data-user-id={item.id}
              className="enter p-4 sm:p-5"
              style={{ animationDelay: `${Math.min(index, 6) * 30}ms` }}
            >
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-4">
                <div className="flex min-w-0 flex-1 items-center gap-3 sm:gap-4">
                  <div className="grid size-11 shrink-0 place-items-center rounded-full bg-accent/15 text-base font-bold text-accent">
                    {name.slice(0, 1).toUpperCase()}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate font-semibold text-ink">{name}</span>
                      <Badge tone={isAdminUser ? 'accent' : 'neutral'}>{isAdminUser ? 'Администратор' : 'Пользователь'}</Badge>
                      <Badge tone={statusTone(status)} data-testid="admin-user-status">{statusLabelFor(item)}</Badge>
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
                      <span className="break-all">{item.email}</span>
                      <span>Регистрация: {formatDate(item.created_at)}</span>
                    </div>
                  </div>
                </div>
                {!isAdminUser && (
                  <div className="flex flex-wrap items-center gap-2 pl-14 sm:pl-0">
                    {status !== 'approved' && (
                      <Button
                        size="sm"
                        disabled={busy}
                        data-testid={`admin-approve-${item.id}`}
                        onClick={() => { setNotice(null); decide.mutate({ id: item.id, action: 'approve' }); }}
                      >
                        <UserCheck size={14} /> {status === 'rejected' ? 'Одобрить снова' : 'Одобрить'}
                      </Button>
                    )}
                    {status !== 'rejected' && (
                      <Button
                        size="sm"
                        variant="danger"
                        disabled={busy}
                        data-testid={`admin-reject-${item.id}`}
                        onClick={() => { setNotice(null); decide.mutate({ id: item.id, action: 'reject' }); }}
                      >
                        <UserX size={14} /> Отклонить
                      </Button>
                    )}
                  </div>
                )}
              </div>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
