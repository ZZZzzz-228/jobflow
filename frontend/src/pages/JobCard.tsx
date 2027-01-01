import { Check, ExternalLink, Eye, Heart, MapPin } from 'lucide-react';
import { api, type Job } from '../lib/api';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { formatDate, previewTitle, professionLabel, safeExternalUrl, salaryDisplay, statusLabel, workFormatLabel } from '../lib/format';
import { getJobReply, type JobReply } from '../lib/jobReply';
import { Badge } from '../components/ui';

const replyHints: Record<JobReply['channel'], string> = {
  telegram: 'Написать в Telegram',
  email: 'Открыть почтовую программу',
  phone: 'Позвонить по номеру из вакансии',
  website: 'Перейти на сайт из объявления',
  original: 'Посмотреть условия отклика в исходной публикации',
};

export function ReplyLink({ job, detail = false }: { job: Job; detail?: boolean }) {
  const client = useQueryClient();
  const record = useMutation({
    mutationFn: (action: 'opened'|'undo'|'applied') => api.jobs.activity(job.id, action),
    onSuccess: async () => {
      await Promise.all([client.invalidateQueries({queryKey:['jobs']}), client.invalidateQueries({queryKey:['job-detail',job.id]})]);
    },
  });
  const reply = getJobReply(job);

  const external = reply && !['phone','email'].includes(reply.channel);
  return (
    <>
    {reply ? <a onClick={() => record.mutate('opened')} className="job-action job-primary" data-testid="job-apply" href={reply.href}
      target={external ? '_blank' : undefined} rel="noopener noreferrer"
      title={replyHints[reply.channel]} aria-description={replyHints[reply.channel]}>
      Откликнуться
    </a> : <span className="text-sm text-muted">Контакты не указаны</span>}
    {(detail || job.opened_at || job.applied_at) && <div className="job-progress">
      <span className={job.applied_at ? 'text-ok' : 'text-muted'}>
        {job.applied_at ? 'Отклик отмечен · ' + formatDate(job.applied_at)
          : job.opened_at ? 'Переход · ' + formatDate(job.opened_at) : 'Уже отправили отклик?'}
      </span>
      <button className="job-confirm" aria-pressed={!!job.applied_at} disabled={record.isPending}
        onClick={() => record.mutate(job.applied_at ? 'undo' : 'applied')}>
        <Check />{job.applied_at ? 'Убрать отметку об отклике' : 'Отметить отклик'}
      </button>
    </div>}
    {record.error && <span role="alert" className="w-full text-sm text-danger">Не удалось сохранить действие. {record.error.message}</span>}
    </>
  );
}

type JobCardProps = {
  job: Job;
  index: number;
  hidden: boolean;
  saving: boolean;
  updatingVisibility: boolean;
  onDetails: () => void;
  onFavorite: () => void;
  onVisibility: () => void;
};

export function JobCard({ job, index, hidden, saving, updatingVisibility, onDetails, onFavorite, onVisibility }: JobCardProps) {
  const original = safeExternalUrl(job.original_url);
  const salary = salaryDisplay(job.salary_raw, job.salary_currency, job.salary_min, job.salary_max, job.salary_period);
  const title = previewTitle(job.title || job.profession);
  const visibilityLabel = hidden ? 'Вернуть в ленту' : 'Скрыть вакансию';
  const favoriteLabel = job.is_favorite ? 'Убрать из избранного' : 'В избранное';
  const location = job.location?.trim();
  const showLocation = location && ![job.work_format, workFormatLabel(job.work_format)].some(
    value => value?.toLowerCase() === location.toLowerCase()
  );
  const sources = job.source_usernames.map(name => '@' + name).join(', ');

  return (
    <article data-testid="job-row" data-job-id={job.id} style={{ animationDelay: Math.min(index, 5) * 24 + 'ms' }}
      className="job-card enter relative border border-line bg-surface"
      onClick={event => {
        if ((event.target as Element).closest('a, button') || window.getSelection()?.toString()) return;
        onDetails();
      }}>
      <div className="job-tools">
        <button type="button" title={visibilityLabel} aria-label={visibilityLabel} onClick={onVisibility}
          data-testid="job-visibility" disabled={updatingVisibility}>
          {hidden ? <Eye /> : (
            <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round">
              <path d="M2 11Q6 5 12 5t10 6q-4 6-10 6T2 11ZM5.5 15l-2 2m6-0.2L9 20m5.5-3.2L15 20m3.5-5 2 2"/>
            </svg>
          )}
        </button>
        <button type="button" title={favoriteLabel} aria-label={favoriteLabel} aria-pressed={job.is_favorite}
          data-testid="job-favorite" disabled={saving} onClick={onFavorite}>
          <Heart className={job.is_favorite ? 'fill-current' : ''} />
        </button>
      </div>
      <h3 className="job-title">
        <button type="button" className="line-clamp-2 text-left hover:text-accent" onClick={onDetails} data-testid="job-title">{title}</button>
      </h3>
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-2">
        <div data-testid="job-salary" className="tnum">
          {salary.amount ? <span className="job-amount">{salary.amount} {salary.period}</span>
            : <span className="text-sm text-muted">Зарплата не указана</span>}
        </div>
        {job.experience && <Badge>{job.experience}</Badge>}
        {job.work_format && job.work_format !== 'unknown' && <Badge>{workFormatLabel(job.work_format)}</Badge>}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
        {original ? <a href={original} target="_blank" rel="noopener noreferrer" aria-label="Открыть оригинал в Telegram"
          data-testid="job-original-link" className="inline-flex min-w-0 items-center gap-1.5 font-medium hover:text-accent">
          <span>{sources || 'Telegram'}</span><ExternalLink className="!size-4 text-faint" />
        </a> : sources && <span>{sources}</span>}
        {job.duplicates_count > 0 && <span className="text-muted">+{job.duplicates_count} публ.</span>}
        {showLocation && <span className="inline-flex items-center gap-1 text-muted"><MapPin className="!size-4" />{location}</span>}
      </div>
      <div className="mt-3 flex flex-wrap gap-2 empty:hidden">
        {job.profession && job.profession !== 'other' && <Badge>{professionLabel(job.profession)}</Badge>}
        {job.matched_keywords?.slice(0, 3).map(kw => <Badge tone="keyword" key={kw}>{kw}</Badge>)}
      </div>
      <footer className="job-footer">
        <div className="job-actions">
          <ReplyLink job={job} />
        </div>
        <div className="job-meta">
          <span className={job.status === 'new' ? 'font-semibold text-ok' : ''}>{statusLabel(job.status)}</span>
          <time dateTime={job.published_at}>{formatDate(job.published_at)}</time>
        </div>
      </footer>
    </article>
  );
}
