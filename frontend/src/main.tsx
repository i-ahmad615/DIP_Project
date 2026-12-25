import '@fontsource-variable/source-sans-3';
import '@mantine/core/styles.css';
import '@mantine/dropzone/styles.css';
import '@mantine/notifications/styles.css';
import './app.css';

import { MantineProvider } from '@mantine/core';
import { Notifications } from '@mantine/notifications';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { theme } from './theme';

// After an update, the files of the last version are gone, and those of the new one can take
// a few seconds to arrive everywhere. Loading the page again gets them. Not without an end,
// because the connection can be the reason as well.
const RELOADS = 3;
function reload() {
  const now = Date.now();
  const earlier: number[] = JSON.parse(sessionStorage.getItem('image-reloads') ?? '[]');
  const recent = earlier.filter((time) => now - time < 60_000);
  if (recent.length >= RELOADS) return;
  sessionStorage.setItem('image-reloads', JSON.stringify([...recent, now]));
  setTimeout(() => window.location.reload(), recent.length * 2000);
}
// Once, even if several files are missing.
window.addEventListener('vite:preloadError', reload, { once: true });

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <MantineProvider theme={theme} forceColorScheme="light">
      <Notifications position="bottom-right" />
      <App />
    </MantineProvider>
  </StrictMode>,
);
