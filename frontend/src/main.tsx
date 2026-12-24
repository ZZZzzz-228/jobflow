import React from 'react';  // React.StrictMode
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { App } from './App';
import { applyTheme, readTheme } from './hooks/theme';
import { syncDesktopApiBase } from './lib/desktop';
import './index.css';

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: false,
      refetchOnWindowFocus: false,
    },
  },
});

applyTheme(readTheme());

function renderApp(root: HTMLElement) {
  createRoot(root).render(
    <React.StrictMode>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </QueryClientProvider>
    </React.StrictMode>,
  );
}

const rootElement = document.getElementById('root');
if (rootElement) {
  void syncDesktopApiBase().catch(() => undefined);
  renderApp(rootElement);
}

