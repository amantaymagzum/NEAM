import { broadcastResponseToMainFrame } from '@azure/msal-browser/redirect-bridge';
broadcastResponseToMainFrame().catch(() => {
  document.body.textContent = 'Окно входа можно закрыть и вернуться в NEAM.';
});
