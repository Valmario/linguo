// Service worker mínimo: torna o Linguo instalável (e destino do "Compartilhar").
// Sem cache: traduções dependem do servidor, então tudo vai direto para a rede.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", () => {});
