import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import { DesktopBootstrap } from './desktop/DesktopBootstrap';
import './index.css';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <DesktopBootstrap>
      <App />
    </DesktopBootstrap>
  </StrictMode>,
);
