// Abre o Linguo com o texto selecionado ou com o endereço da página atual.
// Funciona em qualquer site, inclusive redes sociais: o texto vem da sua própria tela.
const DEFAULT_BASE = "http://127.0.0.1:5000";
const MAX_CHARS = 5000;

async function baseUrl() {
  const { base } = await chrome.storage.sync.get({ base: DEFAULT_BASE });
  return base.replace(/\/+$/, "");
}

async function open(params) {
  const url = `${await baseUrl()}/?${new URLSearchParams(params)}`;
  chrome.tabs.create({ url });
}

const openText = (text) => text?.trim() && open({ text: text.trim().slice(0, MAX_CHARS) });
const openPage = (url) => /^https?:/.test(url || "") && open({ mode: "site", url });

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: "selection", title: "Traduzir \"%s\" com o Linguo", contexts: ["selection"] });
  chrome.contextMenus.create({ id: "page", title: "Traduzir esta página com o Linguo", contexts: ["page"] });
  chrome.contextMenus.create({ id: "link", title: "Traduzir a página do link com o Linguo", contexts: ["link"] });
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId === "selection") openText(info.selectionText);
  if (info.menuItemId === "page") openPage(tab?.url);
  if (info.menuItemId === "link") openPage(info.linkUrl);
});

chrome.action.onClicked.addListener((tab) => openPage(tab?.url));

chrome.commands.onCommand.addListener(async (command, tab) => {
  if (command !== "translate-selection" || !tab?.id) return;
  try {
    // selectionText do menu de contexto corta quebras de linha; aqui lemos a seleção completa.
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id }, func: () => String(getSelection()),
    });
    openText(result);
  } catch {
    // Páginas internas do navegador não permitem leitura da seleção.
  }
});
