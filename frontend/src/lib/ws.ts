import type { QueryClient } from '@tanstack/react-query';
import { getApiBase } from './api';

export type ServerEvent = { type: string; data?: Record<string, unknown>; ts?: string };

export type WsOptions = {
  onEvent?: (event: ServerEvent) => void;
  onStatusChange?: (status: 'connecting' | 'open' | 'closed') => void;
  reconnectDelayMs?: number;
};

export function resolveWebSocketUrl(base = getApiBase()): string {
  const token = localStorage.getItem('access_token');
  const origin = typeof location !== 'undefined' ? location.origin : 'http://localhost';
  const root = base ? new URL(base, origin) : new URL(origin);
  root.protocol = root.protocol === 'https:' ? 'wss:' : 'ws:';
  const apiPath = root.pathname.replace(/\/$/, '');
  root.pathname = `${apiPath}/api/ws`;
  root.search = '';
  root.hash = '';
  if (token) root.searchParams.set('token', token);
  return root.toString();
}

/**
 * Opens a reconnecting WebSocket to the backend. Returns a disposer.
 */
export function openEventSocket(options: WsOptions = {}): () => void {
  if (typeof WebSocket === 'undefined' || !localStorage.getItem('access_token')) return () => undefined;
  let disposed = false;
  let socket: WebSocket | null = null;
  let retryTimer: ReturnType<typeof setTimeout> | null = null;
  let attempt = 0;
  const delay = options.reconnectDelayMs ?? 2000;

  const connect = () => {
    if (disposed) return;
    options.onStatusChange?.('connecting');
    try {
      socket = new WebSocket(resolveWebSocketUrl());
    } catch {
      options.onStatusChange?.('closed');
      schedule();
      return;
    }
    socket.onopen = () => {
      attempt = 0;
      options.onStatusChange?.('open');
    };
    socket.onmessage = (event: MessageEvent) => {
      try {
        const parsed = JSON.parse(String(event.data)) as ServerEvent;
        if (parsed && typeof parsed.type === 'string') options.onEvent?.(parsed);
      } catch {
        /* ignore non-JSON frames */
      }
    };
    socket.onclose = () => {
      if (disposed) return;
      options.onStatusChange?.('closed');
      schedule();
    };
    socket.onerror = () => socket?.close();
  };

  const schedule = () => {
    if (disposed) return;
    attempt += 1;
    const wait = Math.min(delay * Math.min(attempt, 6), 15000);
    retryTimer = setTimeout(connect, wait);
  };

  connect();
  return () => {
    disposed = true;
    if (retryTimer) clearTimeout(retryTimer);
    socket?.close();
  };
}

const JOB_EVENTS = new Set(['job.created', 'job.updated', 'job.deleted']);
const COLLECTOR_EVENTS = new Set(['collector.status', 'collector.message']);

export function connectEvents(queryClient: QueryClient): () => void {
  return openEventSocket({
    onEvent: (event) => {
      if (JOB_EVENTS.has(event.type)) {
        void queryClient.invalidateQueries({ queryKey: ['jobs'] });
        void queryClient.invalidateQueries({ queryKey: ['statistics'] });
      }
      if (COLLECTOR_EVENTS.has(event.type)) {
        void queryClient.invalidateQueries({ queryKey: ['parser'] });
        void queryClient.invalidateQueries({ queryKey: ['telegram'] });
        void queryClient.invalidateQueries({ queryKey: ['sources'] });
      }
    },
  });
}

