import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../lib/api';
import { Badge, Card, CardHeader, EmptyState, ErrorBanner, PageHeader, Select, Skeleton, Sparkline, StatCard, toneForStatus, Button } from '../components/ui';
import { formatDate, formatDateOnly, formatNumber, professionLabel, statusLabel } from '../lib/format';

const PERIODS = [7, 14, 30, 90];

export function AnalyticsPage() {
  const [days, setDays] = useState(30);
  const stats = useQuery({ queryKey: ['statistics', days], queryFn: () => api.statistics(days), retry: false });

  return (
    <div>
      <PageHeader title="Аналитика" description="Динамика поступления вакансий, профессии, зарплаты и активность источников." actions={
        <>
          <Select aria-label="Период" data-testid="analytics-period" className="w-36" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {PERIODS.map((value) => <option key={value} value={value}>За {value} дн.</option>)}
          </Select>
          <Button variant="outline" size="sm" onClick={() => void stats.refetch()}>Обновить</Button>
        </>
      } />
      {stats.error && <ErrorBanner message={(stats.error as Error).message} onRetry={() => void stats.refetch()} />}
      {stats.isLoading && <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24" />)}</div>}
      {stats.data && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard testId="analytics-total-jobs" label="Всего вакансий" value={formatNumber(stats.data.total_jobs)} hint={`Уникальных: ${formatNumber(stats.data.unique_jobs_count)}`} />
            <StatCard label="Дубликаты" value={formatNumber(stats.data.duplicates_count)} hint="Объединённых публикаций" />
            <StatCard label="Новые сегодня" value={formatNumber(stats.data.new_publications)} hint={`Всего публикаций: ${formatNumber(stats.data.publications_total)}`} />
            <StatCard label="Источники" value={`${formatNumber(stats.data.sources_active)} / ${formatNumber(stats.data.sources_total)}`} hint="Активных / всего" />
          </div>

          <div className="mt-4 grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader title="Вакансии по дням" description={`Период ${stats.data.days} дн.`} />
              <div className="px-4 py-4">
                <Sparkline data={stats.data.jobs_by_day.map((d) => ({ label: d.date, value: d.count }))} labelFor={(l) => formatDateOnly(l)} />
                <div className="mt-3 grid grid-cols-7 gap-1 text-center text-[10px] text-faint" aria-hidden="true">
                  {stats.data.jobs_by_day.slice(-14).map((d) => <div key={d.date} title={`${d.date}: ${d.count}`}><div className="tnum text-xs text-ink">{d.count}</div><div>{d.date.slice(8, 10)}.{d.date.slice(5, 7)}</div></div>)}
                </div>
              </div>
            </Card>

            <Card>
              <CardHeader title="Популярные профессии" description="Топ-10 по количеству вакансий" />
              <div className="space-y-2 px-4 py-4">
                {stats.data.top_professions.length === 0 && <EmptyState title="Пока нет профессий" description="Профессии определяются парсером из текста вакансий." />}
                {stats.data.top_professions.map((p) => {
                  const max = Math.max(1, ...stats.data!.top_professions.map((x) => x.count));
                  return (
                    <div key={p.profession}>
                      <div className="flex items-center justify-between text-xs">
                        <span className="text-ink">{professionLabel(p.profession)}</span>
                        <span className="tnum text-muted">{p.count}</span>
                      </div>
                      <div className="mt-1 h-1.5 rounded-full bg-elevated"><div className="h-1.5 rounded-full bg-accent" style={{ width: `${Math.round((p.count / max) * 100)}%` }} /></div>
                    </div>
                  );
                })}
              </div>
            </Card>

            <Card>
              <CardHeader title="Распределение зарплат" description="В пересчёте на USD (ось зарплат)" />
              <div className="space-y-2 px-4 py-4">
                <Sparkline data={stats.data.salary_distribution.map((b) => ({ label: b.bucket_label, value: b.count }))} />
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                  {stats.data.salary_distribution.map((bucket) => (
                    <div key={bucket.bucket} data-testid="salary-bucket" className="rounded-md border border-line bg-elevated/40 px-2.5 py-1.5 text-xs">
                      <div className="text-muted">{bucket.bucket_label}</div>
                      <div className="tnum font-semibold text-ink">{formatNumber(bucket.count)}</div>
                    </div>
                  ))}
                </div>
              </div>
            </Card>

            <Card>
              <CardHeader title="Рейтинг источников" description="Доля вакансий без повторов среди обработанных сообщений за всё время. Реклама и повторы учитываются с момента обновления." />
              <div className="overflow-x-auto">
                <table data-testid="analytics-sources" className="w-full text-left text-xs">
                  <thead className="border-b border-line text-muted">
                    <tr><th className="px-4 py-2">Источник</th><th className="px-2 py-2">Статус</th><th className="px-2 py-2 text-right">Сообщения</th><th className="px-2 py-2 text-right">Вакансии</th><th>Полезные</th><th>Реклама</th><th>Повторы</th><th className="px-2 py-2">Последнее</th></tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {stats.data.source_activity.length === 0 && <tr><td colSpan={8}><EmptyState title="Источников нет" /></td></tr>}
                    {stats.data.source_activity.map((s) => (
                      <tr key={s.source_id}>
                        <td className="px-4 py-2"><div className="font-medium text-ink">{s.title || '@' + s.username}</div><div className="text-faint">@{s.username}</div></td>
                        <td className="px-2 py-2"><Badge tone={toneForStatus(s.status)}>{statusLabel(s.status)}</Badge></td>
                        <td className="tnum px-2 py-2 text-right">{formatNumber(s.messages_total)}</td>
                        <td className="tnum px-2 py-2 text-right">{formatNumber(s.jobs_total)}</td>
                        <td className="px-2 font-semibold text-ok">{s.quality == null ? '—' : s.quality + '%'}</td>
                        {[s.ad_count, s.repeat_count].map((n,i) => <td className="px-2" key={i}>{s.messages_total && n != null ? Math.round(100*n/s.messages_total) + '%' : '—'}</td>)}
                        <td className="px-2 py-2 text-muted">{formatDate(s.last_message_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

