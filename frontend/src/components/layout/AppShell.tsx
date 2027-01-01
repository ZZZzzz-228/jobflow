import React, { useEffect, useState } from 'react';
import { NavLink, useNavigate, useLocation } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import {
  Activity,
  BarChart3,
  Briefcase,
  Compass,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Radio,
  Settings,
  Sun,
  Tags,
  Users,
  X,
} from 'lucide-react';
import { useAuth } from '../../hooks/useAuth';
import { useTheme } from '../../hooks/theme';
import { Button } from '../ui';

export type NavItem = { to: string; label: string; icon: React.ComponentType<{ size?: number | string }> };

export const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Обзор', icon: LayoutDashboard },
  { to: '/jobs', label: 'Вакансии', icon: Briefcase },
  { to: '/sources', label: 'Источники', icon: Radio },
  { to: '/discovery', label: 'Найденные сообщества', icon: Compass },
  { to: '/keywords', label: 'Ключевые слова', icon: Tags },
  { to: '/analytics', label: 'Аналитика', icon: BarChart3 },
  { to: '/monitoring', label: 'Мониторинг', icon: Activity },
  { to: '/settings', label: 'Настройки', icon: Settings },
];

export const ADMIN_NAV_ITEMS: NavItem[] = [
  ...NAV_ITEMS.slice(0, -1),
  { to: '/admin', label: 'Пользователи', icon: Users },
  ...NAV_ITEMS.slice(-1),
];

export const USER_NAV_ITEMS: NavItem[] = [{ to: '/jobs', label: 'Вакансии', icon: Briefcase }];

export function navItemsFor(user: { role?: string } | null): NavItem[] {
  return user?.role === 'admin' ? ADMIN_NAV_ITEMS : USER_NAV_ITEMS;
}

const NAV_TESTIDS: Record<string, string> = {
  '/': 'nav-dashboard',
  '/jobs': 'nav-jobs',
  '/sources': 'nav-sources',
  '/discovery': 'nav-discovery',
  '/keywords': 'nav-keywords',
  '/analytics': 'nav-analytics',
  '/monitoring': 'nav-monitoring',
  '/admin': 'nav-admin',
  '/settings': 'nav-settings',
};

export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const { user, logout } = useAuth();
  const isAdmin = user?.role === 'admin';
  const navItems = navItemsFor(user);
  const { resolved, toggle } = useTheme();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  useEffect(() => {
    const onUnauthorized = () => {
      queryClient.clear();
      navigate('/login', { replace: true });
    };
    window.addEventListener('jobagg:unauthorized', onUnauthorized);
    return () => window.removeEventListener('jobagg:unauthorized', onUnauthorized);
  }, [navigate, queryClient]);

  useEffect(() => {
    if (!mobileOpen) return;
    const close = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMobileOpen(false);
    };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [mobileOpen]);

  const handleLogout = () => {
    logout();
    queryClient.clear();
    navigate('/login', { replace: true });
  };

  const { pathname } = useLocation();
  const links = (
      <nav aria-label="Основная навигация" className="flex flex-col gap-1 xl:flex-row xl:justify-between">
        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              data-testid={NAV_TESTIDS[item.to]}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm transition-colors ${
                  isActive ? 'bg-accent/10 font-semibold text-accent' : 'text-muted hover:bg-elevated hover:text-ink'
                }`
              }
            >
              <Icon size={16} />
              <span>{item.label}</span>
            </NavLink>
          );
        })}
      </nav>
  );
  return (
    <div className="app-shell">
      <header className="border-b border-line">
        <div className="mx-auto max-w-[1400px] px-4 md:px-8">
          <div className="flex h-16 items-center gap-2">
            {isAdmin && <Button variant="ghost" size="sm" className="xl:hidden" aria-label="Открыть меню" data-testid="mobile-menu" onClick={() => setMobileOpen(true)}><Menu /></Button>}
            {isAdmin ? <NavLink to="/" className="mr-auto"><Brand /></NavLink> : (
              <NavLink to="/jobs" data-testid="nav-jobs" aria-label="JobFlow · Вакансии" className="mr-auto"><Brand /></NavLink>
            )}
            {user && (isAdmin
              ? <NavLink to="/settings" className="hidden max-w-xs truncate text-sm font-medium hover:text-accent sm:block">{user.username || user.email}</NavLink>
              : <span className="hidden max-w-xs truncate text-sm font-medium text-muted sm:block">{user.username || user.email}</span>)}
            <Button variant="ghost" size="sm" onClick={toggle} data-testid="theme-toggle" aria-label="Переключить тему">
              {resolved === 'dark' ? <Sun /> : <Moon />}
            </Button>
            <Button variant="outline" size="sm" onClick={handleLogout} data-testid="logout-button" title="Выйти"><LogOut /><span className="hidden sm:inline">Выйти</span></Button>
          </div>
          {isAdmin && <div className="hidden pb-3 xl:block">{links}</div>}
        </div>
      </header>
      {mobileOpen && <div className="overlay fixed inset-0 z-40 xl:hidden" role="dialog" aria-label="Меню" onClick={() => setMobileOpen(false)}>
        <aside className="h-full w-72 overflow-auto bg-surface p-4" onClick={e => e.stopPropagation()}>
          <div className="mb-6 flex items-center justify-between"><Brand /><Button variant="ghost" aria-label="Закрыть меню" onClick={() => setMobileOpen(false)}><X /></Button></div>
          {links}
        </aside>
      </div>}
      <main key={pathname} className="mx-auto max-w-[1400px] px-4 py-6 md:px-8 md:py-8">{children}</main>
    </div>
  );
}

export function Brand() {
  return <span className="flex items-center gap-2 text-2xl font-bold tracking-[-0.045em]">
    <img src="/coffee.png" alt="" width="44" height="44" className="dark:brightness-150" />
    JobFlow
  </span>;
}

