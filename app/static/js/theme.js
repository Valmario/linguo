// Aplica o tema antes da pintura para evitar flash (carregado de forma síncrona no <head>).
try {
  const t = JSON.parse(localStorage.getItem("linguo:settings") || "{}").theme || "system";
  const dark = t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
} catch (_) {}
