import { useAuth } from '../hooks/useAuth';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Activity, Briefcase, Plus, Radio, Sparkles } from 'lucide-react';
import { api } from '../lib/api';
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBanner, PageHeader, Skeleton, Sparkline, StatCard, toneForStatus } from '../components/ui';
import { formatDate, formatDateOnly, formatNumber, professionLabel, salaryDisplay, statusLabel, previewTitle } from '../lib/format';

export function DashboardPage() {
  const { user } = useAuth();
  const days = 14;
  const stats = useQuery({ queryKey: ['statistics', 'dashboard', days], queryFn: () => api.dashboard(days) });
  const recent = useQuery({ queryKey: ['jobs', 'recent'], queryFn: () => api.jobs.list({ page: 1, page_size: 6, sort: 'published_at', order: 'desc' }) });

  return (
    <div>
      <PageHeader
        title={user?.username ? `Здравствуйте, ${user.username}!` : "Обзор"}
        description={stats.data ? `За сегодня найдено вакансий: ${formatNumber(stats.data.jobs_today)} · Активных источников: ${stats.data.sources_active}` : undefined}
        actions={
          <>
            <Link to="/sources"><Button variant="secondary" size="sm" data-testid="dashboard-add-source"><Plus size={14} /> Добавить источник</Button></Link>
            <Link to="/jobs"><Button size="sm" data-testid="dashboard-open-jobs">Открыть вакансии</Button></Link>
          </>
        }
      />

      {stats.isLoading && (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24" />)}
        </div>
      )}
      {stats.error && <ErrorBanner message={(stats.error as Error).message} onRetry={() => void stats.refetch()} />}
      {stats.data && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard testId="stat-total-jobs" label="Всего вакансий" value={formatNumber(stats.data.total_jobs)} hint={`Уникальных: ${formatNumber(stats.data.unique_jobs_count)}`} icon={<Briefcase size={16} />} />
            <StatCard testId="stat-new-jobs" label="Новые вакансии" value={formatNumber(stats.data.new_jobs)} hint={`Сегодня: ${formatNumber(stats.data.jobs_today)}`} icon={<Sparkles size={16} />} />
            <StatCard testId="stat-sources" label="Источники" value={formatNumber(stats.data.sources_total)} hint={`Активных: ${formatNumber(stats.data.sources_active)}`} icon={<Radio size={16} />} />
            <StatCard testId="stat-active-parsers" label="Активные парсеры" value={formatNumber(stats.data.active_parsers)} hint={`Новых публикаций сегодня: ${formatNumber(stats.data.new_publications)}`} icon={<Activity size={16} />} />
          </div>

          <div className="mt-4 grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader title="Поступление вакансий" description={`За последние ${stats.data.days} дн.`} actions={<Badge tone="accent">Всего {formatNumber(stats.data.total_jobs)}</Badge>} />
              <div className="px-4 py-4">
                {stats.data.jobs_by_day.length === 0 ? (
                  <EmptyState title="Нет данных для графика" />
                ) : (
                  <>
                    <Sparkline data={stats.data.jobs_by_day.map((d) => ({ label: d.date, value: d.count }))} labelFor={(l) => formatDateOnly(l)} />
                    <div className="tnum mt-2 flex justify-between text-[11px] text-faint">
                      <span>{formatDateOnly(stats.data.jobs_by_day[0]?.date)}</span>
                      <span>{formatDateOnly(stats.data.jobs_by_day[stats.data.jobs_by_day.length - 1]?.date)}</span>
                    </div>
                  </>
                )}
              </div>
            </Card>
            <Card>
              <CardHeader title="Топ профессий" description="По всем вакансиям" />
              <div className="space-y-2 px-4 py-4">
                {stats.data.top_professions.length === 0 && <EmptyState title="Пока нет данных" description="Добавьте ключевые слова и источник, чтобы начать сбор." />}
                {stats.data.top_professions.map((p) => (
                  <div key={p.profession} className="flex items-center justify-between gap-2 text-sm">
                    <span className="truncate text-ink">{professionLabel(p.profession)}</span>
                    <span className="tnum font-medium text-muted">{p.count}</span>
                  </div>
                ))}
              </div>
            </Card>
          </div>
        </>
      )}

      <Card className="mt-4">
        <CardHeader title="Последние вакансии" description="Свежие публикации из Telegram-источников" actions={<Link to="/jobs" className="text-xs text-accent hover:underline">Все вакансии →</Link>} />
        {recent.isLoading && <div className="p-4"><Skeleton className="h-16" /></div>}
        {recent.error && <div className="p-4"><ErrorBanner message={(recent.error as Error).message} onRetry={() => void recent.refetch()} /></div>}
        {recent.data && recent.data.items.length === 0 && (
          <EmptyState
            title="Вакансий пока нет"
            description="Подключите Telegram-аккаунт в настройках, добавьте источники и ключевые слова."
            action={<Link to="/sources"><Button size="sm" variant="secondary">Добавить источник</Button></Link>}
          />
        )}
        {recent.data && recent.data.items.length > 0 && (
          <div className="grid gap-3 p-4 md:grid-cols-2">
            {recent.data.items.map((job) => {
              const salary = salaryDisplay(job.salary_raw, job.salary_currency, job.salary_min, job.salary_max, job.salary_period);
              return (
              <Link key={job.id} to={`/jobs?job=${job.id}`} className="lift flex flex-col justify-between gap-3 rounded-lg bg-elevated/60 p-4 text-sm hover:bg-accent/10">
                <div className="min-w-0 flex-1">
                  <div className="mb-1 line-clamp-2 text-lg font-semibold text-accent">{previewTitle(job.title || job.profession)}</div>
                  <div className="text-xs text-muted">
                    {formatDate(job.published_at)} · {job.source_usernames.join(', ') || 'Источник не указан'}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span className="mr-auto flex flex-wrap items-baseline gap-x-1.5">
                    <span className="tnum font-semibold">{salary.amount ?? 'Зарплата не указана'}</span>
                    {salary.period && <span className="text-xs text-muted">{salary.period}</span>}
                  </span>
                  <Badge tone={toneForStatus(job.status)}>{statusLabel(job.status)}</Badge>
                </div>
              </Link>
              );
            })}
          </div>
        )}
      </Card>
    </div>
  );
}

