import React from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App';
import ErrorBoundary from './components/ErrorBoundary';
import { I18nProvider } from './lib/i18n';
import { AuthProvider, ConfigProvider, ToastProvider } from './lib/store';
import { installErrorReporting } from './lib/report';
import './styles.css';

installErrorReporting();

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <ToastProvider>
        <ConfigProvider>
          <AuthProvider>
            <I18nProvider><ErrorBoundary><App /></ErrorBoundary></I18nProvider>
          </AuthProvider>
        </ConfigProvider>
      </ToastProvider>
    </BrowserRouter>
  </React.StrictMode>
);

if ('serviceWorker' in navigator && import.meta.env.PROD) {
  window.addEventListener('load', () => navigator.serviceWorker.register(`/sw.js?v=${typeof __BUILD__ !== 'undefined' ? __BUILD__ : '0'}`).catch(() => {}));
}
