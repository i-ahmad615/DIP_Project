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

// After an update, the files of the last version are gone. Loading the page again gets the
// new version. Not twice in a row, because the connection can be the reason as well.
window.addEventListener('vite:preloadError', () => {
  const last = Number(sessionStorage.getItem('image-reload'));
  if (Date.now() - last < 60_000) return;
  sessionStorage.setItem('image-reload', String(Date.now()));
  window.location.reload();
});

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <MantineProvider theme={theme} forceColorScheme="light">
      <Notifications position="bottom-right" />
      <App />
    </MantineProvider>
  </StrictMode>,
);
