import { API_BASE_KEY, getApiBase, setApiBase as persistApiBase } from './api';

type TauriInvoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;

function invoke(): TauriInvoke | null {
  if (typeof window === 'undefined') return null;
  const internals = window.__TAURI_INTERNALS__ as { invoke?: TauriInvoke } | undefined;
  if (internals && typeof internals.invoke === 'function') return internals.invoke.bind(internals);
  const core = window.__TAURI__?.core;
  if (core && typeof core.invoke === 'function') return core.invoke.bind(core);
  return null;
}

export function isTauri(): boolean {
  return invoke() !== null;
}

/** Resolves the API base URL: Tauri app config first, then localStorage/env. */
export async function getDesktopApiBase(): Promise<string> {
  const call = invoke();
  if (call) {
    try {
      const value = await call('get_api_base');
      if (typeof value === 'string' && value.trim()) return value.replace(/\/$/, '');
    } catch {
      /* fall through to browser storage */
    }
  }
  return getApiBase();
}

export async function setDesktopApiBase(value: string): Promise<void> {
  const cleaned = value.trim().replace(/\/$/, '');
  persistApiBase(cleaned);
  const call = invoke();
  if (call) {
    try {
      await call('set_api_base', { apiBase: cleaned });
    } catch {
      /* browser storage already updated */
    }
  }
}

export async function syncDesktopApiBase(): Promise<void> {
  const base = await getDesktopApiBase();
  if (base) localStorage.setItem(API_BASE_KEY, base);
  else localStorage.removeItem(API_BASE_KEY);
}

