import { Inbox, X, CircleAlert } from 'lucide-react';
import React from 'react';

export function Card({ className = '', children, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={`panel enter min-w-0 rounded-xl border border-line bg-surface ${className}`} {...props}>
      {children}
    </div>
  );
}

export function CardHeader({
  title,
  description,
  actions,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4">
      <div>
        <h3 className="text-lg font-semibold text-ink">{title}</h3>
        {description && <p className="mt-0.5 text-xs text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function StatCard({
  label,
  value,
  hint,
  icon,
  testId,
}: {
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
  icon?: React.ReactNode;
  testId?: string;
}) {
  return (
    <div data-testid={testId} className="lift enter rounded-xl border border-line bg-surface p-5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium text-muted">{label}</span>
        {icon && <span className="grid size-9 place-items-center rounded-lg bg-accent/10 text-accent">{icon}</span>}
      </div>
      <div className="tnum mt-2 text-3xl font-semibold text-ink">{value}</div>
      {hint && <div className="mt-0.5 text-xs text-faint">{hint}</div>}
    </div>
  );
}

const TONES: Record<string, string> = {
  neutral: 'bg-elevated text-muted border-line',
  accent: 'bg-accent/15 text-accent border-accent/30',
  ok: 'bg-ok/15 text-ok border-ok/30',
  keyword: 'border-emerald-700 bg-emerald-700 text-white dark:border-emerald-500 dark:bg-emerald-500 dark:text-emerald-950',
  warn: 'bg-warn/15 text-warn border-warn/30',
  danger: 'bg-danger/15 text-danger border-danger/30',
};

export function Badge({
  tone = 'neutral',
  children,
  className = '',
  ...props
}: React.HTMLAttributes<HTMLSpanElement> & { tone?: keyof typeof TONES }) {
  return (
    <span
      className={`inline-flex items-center gap-1 max-w-full rounded-md px-2 py-1 text-xs font-medium ${TONES[tone] ?? TONES.neutral} ${className}`}
      {...props}
    >
      {children}
    </span>
  );
}

export function toneForStatus(status?: string | null): keyof typeof TONES {
  switch ((status || '').toLowerCase()) {
    case 'active':
    case 'running':
    case 'ok':
    case 'success':
    case 'verified':
    case 'relevant':
    case 'added':
      return 'ok';
    case 'pending':
    case 'starting':
    case 'stopping':
    case 'paused':
    case 'reconnecting':
    case 'warn':
    case 'viewed':
      return 'warn';
    case 'error':
    case 'unreachable':
    case 'rejected':
    case 'danger':
      return 'danger';
    case 'authorized':
    case 'new':
      return 'accent';
    default:
      return 'neutral';
  }
}

export function Skeleton({ className = '' }: { className?: string }) {
  return <div className={`skeleton rounded-md bg-elevated ${className}`} />;
}

export function EmptyState({
  title,
  description,
  action,
  testId,
}: {
  title: string;
  description?: string;
  action?: React.ReactNode;
  testId?: string;
}) {
  return (
    <div data-testid={testId} className="flex flex-col items-center justify-center gap-2 px-6 py-12 text-center">
      <span className="rounded-lg bg-elevated p-3 text-muted"><Inbox /></span>
      <div className="text-lg font-medium text-ink">{title}</div>
      {description && <div className="max-w-md text-xs text-muted">{description}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function ErrorBanner({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-danger/40 bg-danger/10 px-3 py-2 text-sm text-danger">
      <span className="flex items-center gap-2"><CircleAlert />{message}</span>
      {onRetry && (
        <button type="button" onClick={onRetry} className="text-xs underline underline-offset-2">
          Повторить
        </button>
      )}
    </div>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h2 className="text-3xl font-bold text-ink">{title}</h2>
        {description && <p className="mt-1 text-sm text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Sparkline({
  data,
  height = 176,
  labelFor,
}: {
  data: { label: string; value: number }[];
  height?: number;
  labelFor?: (label: string) => string;
}) {
  if (!data.length) return <div className="text-xs text-faint">Нет данных</div>;
  const max = Math.max(1, ...data.map((d) => d.value));
  const ceiling = max > 1 ? Math.ceil(max / 2) * 2 : 1;
  return (
    <div role="img" aria-label="График по дням" className="tnum relative ml-10 mt-4 flex items-end justify-around text-xs text-muted" style={{height}}>
      {[0, ceiling/2, ceiling].filter(Number.isInteger).map(value =>
        <div key={value} className="absolute inset-x-0 border-t border-dashed border-line" style={{bottom: value/ceiling*100+'%'}}>
          <span className="absolute -top-2 right-full mr-2 whitespace-nowrap leading-none">{value}</span>
        </div>)}
      {data.map(d => (
        <div key={d.label} className="group relative flex h-full flex-1 items-end justify-center hover:bg-elevated"
          title={`${labelFor?.(d.label) ?? d.label}: ${d.value}`}>
          <div className="w-2/3 max-w-10 rounded-t-md bg-accent/80 group-hover:bg-accent" style={{height:d.value/ceiling*100+'%'}} />
          {data.length <= 14 && d.value > 0 && <span className="absolute hidden font-semibold sm:block" style={{bottom:d.value/ceiling*100+'%'}}>{d.value}</span>}
        </div>
      ))}
    </div>
  );
}

export function Modal({
  title,
  theId,
  onClose,
  children,
  footer,
  width = 'max-w-lg',
}: {
  title: string;
  theId?: string;
  onClose: () => void;
  children: React.ReactNode;
  footer?: React.ReactNode;
  width?: string;
}) {
  const [closing, setClosing] = React.useState(false);
  const close = () => setClosing(true);
  const callback = React.useRef(onClose);
  callback.current = onClose;
  React.useEffect(() => {
    if (!closing) return;
    const id = setTimeout(() => callback.current(), window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 0 : 150);
    return () => clearTimeout(id);
  }, [closing]);
  React.useEffect(() => {
    const escape = (e: KeyboardEvent) => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', escape);
    return () => document.removeEventListener('keydown', escape);
  }, []);
  return (
    <div className={`overlay fixed inset-0 z-50 flex items-center justify-center p-3 ${closing ? 'closing' : ''}`} onMouseDown={(e) => { if (e.target === e.currentTarget) close(); }}>
      <div data-testid={theId} role="dialog" aria-modal="true" aria-label={title} className={`flex max-h-[88vh] w-full flex-col overflow-hidden rounded-xl border border-line bg-surface shadow-pop ${width}`}>
        <div className="flex items-center justify-between border-b border-line px-5 py-4">
          <h3 className="line-clamp-2 text-lg font-semibold text-ink">{title}</h3>
          <button type="button" aria-label="Закрыть" onClick={close} className="rounded-md px-2 text-muted hover:bg-elevated"><X /></button>
        </div>
        <div className="overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-line px-5 py-4">{footer}</div>}
      </div>
    </div>
  );
}

