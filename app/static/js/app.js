// Linguo — frontend
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const CSRF = $('meta[name="csrf-token"]').content;
const MAX_CHARS = Number(document.body.dataset.maxChars);
const DEBOUNCE_MS = 650;
const REQUEST_TIMEOUT_MS = 20000;
const PREFERRED_VARIANT = { en: "en-us", pt: "pt-br", zh: "zh-hans" };

const el = {
  source: $("#source-lang"), target: $("#target-lang"), swap: $("#swap-btn"),
  text: $("#source-text"), output: $("#target-text"), targetPane: $("#target-pane"),
  counter: $("#counter"), detected: $("#detected"), clear: $("#clear-btn"),
  translateBtn: $("#translate-btn"), paste: $("#paste-btn"),
  listenSource: $("#listen-source"), listenTarget: $("#listen-target"),
  copy: $("#copy-btn"), fav: $("#fav-btn"), share: $("#share-btn"),
};

// ---------------- Configurações locais ----------------
const settings = Object.assign(
  { auto: true, history: true, theme: "system", rate: 1, source: "auto", target: "en" },
  readStorage()
);
function readStorage() {
  try { return JSON.parse(localStorage.getItem("linguo:settings") || "{}"); } catch { return {}; }
}
function saveSettings() {
  try { localStorage.setItem("linguo:settings", JSON.stringify(settings)); } catch { /* modo privado */ }
}

// ---------------- API ----------------
class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

async function api(path, { method = "GET", body, signal, timeout = REQUEST_TIMEOUT_MS } = {}) {
  const ctrl = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => { timedOut = true; ctrl.abort(); }, timeout);
  const isForm = body instanceof FormData;
  signal?.addEventListener("abort", () => ctrl.abort(), { once: true });
  try {
    const res = await fetch(path, {
      method, signal: ctrl.signal, credentials: "same-origin",
      headers: isForm ? { "X-CSRFToken": CSRF } : { "Content-Type": "application/json", "X-CSRFToken": CSRF },
      body: body === undefined || isForm ? body : JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new ApiError(data.error || `Erro inesperado (${res.status}).`, res.status);
    return data;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err.name === "AbortError" && !timedOut) throw err;
    throw new ApiError(timedOut ? "A requisição demorou demais. Tente novamente." : "Sem conexão com o servidor.", 0);
  } finally {
    clearTimeout(timer);
  }
}

// ---------------- Idiomas ----------------
const langs = { source: [], target: [] };
const displayNames = (() => {
  try { return new Intl.DisplayNames(["pt-BR"], { type: "language", fallback: "none" }); } catch { return null; }
})();
const providerNames = new Map();

function langName(code) {
  if (!code || code === "und") return "Desconhecido";
  let name;
  try { name = displayNames?.of(code); } catch { /* código fora do padrão BCP 47 */ }
  name = name || providerNames.get(code) || code.toUpperCase();
  return name.charAt(0).toUpperCase() + name.slice(1);
}

function matchCode(list, code) {
  if (!code) return null;
  code = code.toLowerCase();
  if (list.includes(code)) return code;
  const base = code.split("-")[0];
  if (list.includes(base)) return base;
  if (list.includes(PREFERRED_VARIANT[base])) return PREFERRED_VARIANT[base];
  return list.find((c) => c.split("-")[0] === base) || null;
}

function fillSelect(select, codes, keepFirst) {
  const collator = new Intl.Collator("pt-BR");
  const options = codes.map((c) => [c, langName(c)]).sort((a, b) => collator.compare(a[1], b[1]));
  select.replaceChildren(...(keepFirst ? [select.options[0]] : []),
    ...options.map(([value, label]) => new Option(label, value)));
}

async function loadLanguages() {
  try {
    const data = await api("/api/languages");
    for (const kind of ["source", "target"]) {
      langs[kind] = data[kind].map((l) => l.code.toLowerCase());
      data[kind].forEach((l) => providerNames.set(l.code.toLowerCase(), l.name));
    }
    fillSelect(el.source, langs.source, true);
    fillSelect(el.target, langs.target, false);
    el.source.value = settings.source === "auto" ? "auto" : matchCode(langs.source, settings.source) || "auto";
    el.target.value = matchCode(langs.target, settings.target) || matchCode(langs.target, "en") || langs.target[0];
    return true;
  } catch (err) {
    showOutputError(`${err.message} Os idiomas não puderam ser carregados.`);
    return false;
  }
}

// ---------------- Tradução ----------------
let current = null;      // última tradução exibida
let inflight = null;     // AbortController da requisição em andamento
let lastKey = "";
let debounceTimer = 0;

function requestKey() { return [el.text.value, el.source.value, el.target.value, settings.history].join("\u0000"); }

async function translate({ force = false } = {}) {
  clearTimeout(debounceTimer);
  const text = el.text.value;
  if (!text.trim()) { inflight?.abort(); resetOutput(); return; }
  if (!el.target.value) return;

  const key = requestKey();
  if (!force && key === lastKey) return;

  inflight?.abort();
  const ctrl = (inflight = new AbortController());
  setBusy(true);
  try {
    const data = await api("/api/translate", {
      method: "POST", signal: ctrl.signal,
      body: { text, source: el.source.value, target: el.target.value, save: settings.history },
    });
    lastKey = key;
    current = { ...data, source_text: text };
    renderOutput();
  } catch (err) {
    if (err.name === "AbortError") return;
    lastKey = "";
    showOutputError(err.message);
  } finally {
    if (inflight === ctrl) { inflight = null; setBusy(false); }
  }
}

function scheduleTranslate() {
  clearTimeout(debounceTimer);
  if (!el.text.value.trim()) { inflight?.abort(); resetOutput(); return; }
  el.output.classList.toggle("is-stale", Boolean(current));
  if (settings.auto) debounceTimer = setTimeout(translate, DEBOUNCE_MS);
}

function setBusy(busy) {
  el.targetPane.setAttribute("aria-busy", String(busy));
  el.translateBtn.disabled = busy;
}

function renderOutput() {
  el.output.classList.remove("is-error", "is-stale");
  el.output.textContent = current.translated_text;
  el.detected.hidden = !current.detected;
  if (current.detected) {
    const label = Object.assign(document.createElement("span"), { className: "detected__label", textContent: "Detectado: " });
    el.detected.replaceChildren(label, langName(current.source_lang));
    el.detected.title = `Idioma detectado: ${langName(current.source_lang)}`;
  }
  setResultActions(true);
  updateFavButton();
}

function resetOutput() {
  current = null; lastKey = "";
  el.output.classList.remove("is-error", "is-stale");
  el.output.innerHTML = '<span class="placeholder">Tradução</span>';
  el.detected.hidden = true;
  setResultActions(false);
  updateFavButton();
}

function showOutputError(message) {
  current = null;
  el.output.classList.remove("is-stale");
  el.output.classList.add("is-error");
  el.output.textContent = message;
  setResultActions(false);
  updateFavButton();
}

function setResultActions(enabled) {
  for (const b of [el.copy, el.share, el.fav]) b.disabled = !enabled;
  el.listenTarget.disabled = !enabled || !("speechSynthesis" in window);
}

function updateCounter() {
  const n = el.text.value.length;
  el.counter.textContent = `${n.toLocaleString("pt-BR")} / ${MAX_CHARS.toLocaleString("pt-BR")}`;
  el.counter.classList.toggle("is-near", n >= MAX_CHARS * 0.9 && n < MAX_CHARS);
  el.counter.classList.toggle("is-full", n >= MAX_CHARS);
  el.clear.hidden = n === 0;
}

function swapLanguages() {
  if (mode !== "text") {
    if (el.source.value === "auto") return toast("Escolha o idioma de origem para inverter.");
    const [s, t] = [matchCode(langs.source, el.target.value), matchCode(langs.target, el.source.value)];
    if (!s || !t) return toast("Essa combinação não pode ser invertida com o provedor atual.", "error");
    el.swap.classList.toggle("is-flipped");
    [el.source.value, el.target.value] = [s, t];
    persistLangs();
    return onLanguageChange();
  }
  let from = el.source.value;
  if (from === "auto") {
    if (!current?.detected || current.source_lang === "und") return toast("Digite um texto para detectar o idioma antes de inverter.");
    from = current.source_lang;
  }
  const newSource = matchCode(langs.source, el.target.value);
  const newTarget = matchCode(langs.target, from);
  if (!newSource || !newTarget) return toast("Essa combinação não pode ser invertida com o provedor atual.", "error");

  el.swap.classList.toggle("is-flipped");
  const translated = current?.translated_text;
  el.source.value = newSource;
  el.target.value = newTarget;
  if (translated) el.text.value = translated;
  persistLangs(); updateCounter();
  translate({ force: true });
}

function persistLangs() {
  settings.source = el.source.value;
  settings.target = el.target.value;
  saveSettings();
}

// ---------------- Ações ----------------
async function copyText(text, msg = "Tradução copiada") {
  try { await navigator.clipboard.writeText(text); toast(msg, "success"); }
  catch { toast("Não foi possível copiar. Verifique as permissões do navegador.", "error"); }
}

async function pasteText() {
  try {
    const clip = await navigator.clipboard.readText();
    if (!clip) return toast("A área de transferência está vazia.");
    const { selectionStart: s, selectionEnd: e, value } = el.text;
    el.text.value = (value.slice(0, s) + clip + value.slice(e)).slice(0, MAX_CHARS);
    if (value.length + clip.length > MAX_CHARS) toast(`Texto cortado no limite de ${MAX_CHARS} caracteres.`);
    updateCounter(); el.text.focus(); scheduleTranslate();
  } catch {
    toast("Permita o acesso à área de transferência ou use Ctrl+V.", "error");
  }
}

let speakingBtn = null;
function speak(text, lang, btn) {
  if (!("speechSynthesis" in window)) return toast("Seu navegador não oferece síntese de voz.", "error");
  const synth = window.speechSynthesis;
  const wasThis = speakingBtn === btn;
  synth.cancel(); speakingBtn?.classList.remove("is-speaking"); speakingBtn = null;
  if (wasThis || !text.trim()) return;

  const utter = new SpeechSynthesisUtterance(text);
  const base = lang.split("-")[0];
  const voices = synth.getVoices();
  const voice = voices.find((v) => v.lang.toLowerCase() === lang) || voices.find((v) => v.lang.toLowerCase().startsWith(base));
  if (voice) utter.voice = voice;
  else if (voices.length) toast(`Nenhuma voz em ${langName(lang)} instalada; usando a voz padrão.`);
  utter.lang = voice?.lang || lang;
  utter.rate = Number(settings.rate) || 1;
  utter.onend = utter.onerror = () => { btn.classList.remove("is-speaking"); if (speakingBtn === btn) speakingBtn = null; };
  btn.classList.add("is-speaking"); speakingBtn = btn;
  synth.speak(utter);
}

async function listenSource() {
  const text = el.text.value;
  if (!text.trim()) return toast("Não há texto para ouvir.");
  let lang = el.source.value;
  if (lang === "auto") {
    if (current?.detected && current.source_text === text) lang = current.source_lang;
    else {
      try { lang = (await api("/api/detect", { method: "POST", body: { text } })).language; }
      catch (err) { return toast(err.message, "error"); }
    }
  }
  speak(text, lang, el.listenSource);
}

async function toggleFavorite() {
  if (!current) return;
  try {
    if (current.favorite_id) {
      await api(`/api/favorites/${current.favorite_id}`, { method: "DELETE" });
      current.favorite_id = null;
      toast("Removido dos favoritos");
    } else {
      const body = current.id ? { translation_id: current.id } : {
        source_text: current.source_text, translated_text: current.translated_text,
        source_lang: current.source_lang, target_lang: current.target_lang,
      };
      current.favorite_id = (await api("/api/favorites", { method: "POST", body })).id;
      toast("Adicionado aos favoritos", "success");
    }
    updateFavButton();
  } catch (err) { toast(err.message, "error"); }
}

function updateFavButton() {
  const on = Boolean(current?.favorite_id);
  el.fav.setAttribute("aria-pressed", String(on));
  el.fav.setAttribute("aria-label", on ? "Remover dos favoritos" : "Favoritar tradução");
}

async function share() {
  if (!current) return;
  const url = new URL(location.origin + location.pathname);
  const params = { text: current.source_text, sl: el.source.value, tl: current.target_lang };
  Object.entries(params).forEach(([k, v]) => url.searchParams.set(k, v));
  const link = url.toString();
  const payload = {
    title: "Tradução — Linguo",
    text: `${current.source_text}\n\n${current.translated_text}`,
    ...(link.length < 2000 ? { url: link } : {}),
  };
  if (navigator.share) {
    try { await navigator.share(payload); return; }
    catch (err) { if (err.name === "AbortError") return; }
  }
  copyText(link.length < 2000 ? link : payload.text, link.length < 2000 ? "Link copiado" : "Tradução copiada");
}

// ---------------- Listas (histórico e favoritos) ----------------
const lists = {
  history: { endpoint: "/api/history", list: $("#history-list"), empty: $("#history-empty"), more: $("#history-more"), search: $("#history-search"), offset: 0, ctrl: null },
  favorites: { endpoint: "/api/favorites", list: $("#favorites-list"), empty: $("#favorites-empty"), more: $("#favorites-more"), search: $("#favorites-search"), lang: $("#favorites-lang"), offset: 0, ctrl: null },
};
const dateFmt = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });

async function loadList(kind, { append = false } = {}) {
  const s = lists[kind];
  s.ctrl?.abort();
  const ctrl = (s.ctrl = new AbortController());
  if (!append) s.offset = 0;
  const params = new URLSearchParams({ limit: 30, offset: s.offset });
  const q = s.search.value.trim();
  if (q) params.set("q", q);
  if (s.lang?.value) params.set("lang", s.lang.value);

  try {
    const data = await api(`${s.endpoint}?${params}`, { signal: ctrl.signal });
    const nodes = data.items.map((item) => buildItem(item, kind));
    append ? s.list.append(...nodes) : s.list.replaceChildren(...nodes);
    s.offset += data.items.length;
    s.more.hidden = s.offset >= data.total;
    const isEmpty = s.list.children.length === 0;
    s.empty.hidden = !isEmpty;
    const filtered = Boolean(q || s.lang?.value);
    const p = $(".empty__text", s.empty);
    p.textContent = filtered ? p.dataset.search : p.dataset.default;
    if (kind === "favorites") updateFavoriteLangs(data.languages);
    lucide.createIcons();
  } catch (err) {
    if (err.name !== "AbortError") toast(err.message, "error");
  }
}

function updateFavoriteLangs(codes) {
  const sel = lists.favorites.lang;
  const value = sel.value;
  sel.replaceChildren(sel.options[0], ...codes.map((c) => new Option(langName(c), c)));
  sel.value = codes.includes(value) ? value : "";
}

function buildItem(item, kind) {
  const node = $("#item-template").content.firstElementChild.cloneNode(true);
  node.dataset.id = item.id;
  $(".item__langs", node).textContent = `${langName(item.source_lang)} → ${langName(item.target_lang)}`;
  const time = $(".item__time", node);
  time.dateTime = item.created_at;
  time.textContent = dateFmt.format(new Date(item.created_at));
  $(".item__source", node).textContent = item.source_text;
  $(".item__target", node).textContent = item.translated_text;

  const favBtn = $('[data-action="favorite"]', node);
  const delBtn = $('[data-action="delete"]', node);
  if (kind === "favorites") {
    favBtn.remove();
    delBtn.setAttribute("aria-label", "Remover dos favoritos");
    delBtn.title = "Remover dos favoritos";
  } else {
    setPressed(favBtn, item.favorite_id);
  }

  node.addEventListener("click", async (ev) => {
    const btn = ev.target.closest("[data-action]");
    if (!btn) return;
    const action = btn.dataset.action;
    if (action === "copy") return copyText(item.translated_text);
    if (action === "open") return openInTranslator(item);
    if (action === "favorite") return toggleItemFavorite(item, btn);
    if (action === "delete") return deleteItem(item, kind, node);
  });
  return node;
}

function setPressed(btn, on) {
  btn.setAttribute("aria-pressed", String(Boolean(on)));
  btn.setAttribute("aria-label", on ? "Remover dos favoritos" : "Favoritar");
}

async function toggleItemFavorite(item, btn) {
  try {
    if (item.favorite_id) {
      await api(`/api/favorites/${item.favorite_id}`, { method: "DELETE" });
      item.favorite_id = null; toast("Removido dos favoritos");
    } else {
      item.favorite_id = (await api("/api/favorites", { method: "POST", body: { translation_id: item.id } })).id;
      toast("Adicionado aos favoritos", "success");
    }
    setPressed(btn, item.favorite_id);
    if (current?.id === item.id) { current.favorite_id = item.favorite_id; updateFavButton(); }
  } catch (err) { toast(err.message, "error"); }
}

async function deleteItem(item, kind, node) {
  const isFav = kind === "favorites";
  const ok = await confirmDialog(
    isFav ? "Remover favorito?" : "Excluir do histórico?",
    isFav ? "A tradução continuará no histórico, se existir." : "Esta tradução será removida permanentemente.",
    isFav ? "Remover" : "Excluir"
  );
  if (!ok) return;
  try {
    await api(`${lists[kind].endpoint}/${item.id}`, { method: "DELETE" });
    if (isFav && current?.favorite_id === item.id) { current.favorite_id = null; updateFavButton(); }
    if (!isFav && current?.id === item.id) current.id = null;
    node.classList.add("is-leaving");
    setTimeout(() => { node.remove(); lists[kind].offset--; if (!lists[kind].list.children.length) loadList(kind); }, 200);
    toast(isFav ? "Favorito removido" : "Tradução excluída");
  } catch (err) { toast(err.message, "error"); }
}

function openInTranslator(item) {
  el.source.value = matchCode(langs.source, item.source_lang) || "auto";
  el.target.value = matchCode(langs.target, item.target_lang) || el.target.value;
  el.text.value = item.source_text;
  persistLangs(); updateCounter();
  goTo("translate");
  translate({ force: true });
  el.text.focus();
}

// ---------------- Navegação ----------------
const VIEWS = { "": "translate", "#historico": "history", "#favoritos": "favorites", "#configuracoes": "settings" };
const HASHES = Object.fromEntries(Object.entries(VIEWS).map(([h, v]) => [v, h]));

function showView(view) {
  $$(".view").forEach((s) => (s.hidden = s.id !== `view-${view}`));
  $$(".nav__item").forEach((b) => (b.dataset.view === view ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current")));
  if (view === "history" || view === "favorites") loadList(view);
  document.title = `Linguo · ${$(`#view-${view} .page-title`).textContent}`;
}
function goTo(view) {
  const hash = HASHES[view];
  if (hash) {
    if (location.hash !== hash) location.hash = hash; // hashchange chama showView
    else showView(view);
  } else {
    if (location.hash) history.pushState(null, "", location.pathname + location.search);
    showView(view);
  }
}
window.addEventListener("hashchange", () => showView(VIEWS[location.hash] || "translate"));

// ---------------- Tema ----------------
const darkQuery = matchMedia("(prefers-color-scheme: dark)");
function applyTheme() {
  const dark = settings.theme === "dark" || (settings.theme === "system" && darkQuery.matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  const radio = $(`input[name="theme"][value="${settings.theme}"]`);
  if (radio) radio.checked = true;
}
darkQuery.addEventListener("change", applyTheme);

// ---------------- Diálogo e toasts ----------------
function confirmDialog(title, text, okLabel) {
  const dlg = $("#confirm-dialog");
  $("#confirm-title").textContent = title;
  $("#confirm-text").textContent = text;
  $("#confirm-ok").textContent = okLabel;
  dlg.returnValue = "";
  dlg.showModal();
  return new Promise((resolve) => dlg.addEventListener("close", () => resolve(dlg.returnValue === "ok"), { once: true }));
}

function toast(message, type = "info") {
  const icon = { success: "check", error: "circle-alert", info: "info" }[type];
  const node = document.createElement("div");
  node.className = `toast toast--${type}`;
  node.innerHTML = `<i data-lucide="${icon}"></i><span></span>`;
  node.querySelector("span").textContent = message;
  $("#toasts").append(node);
  lucide.createIcons();
  setTimeout(() => { node.classList.add("is-leaving"); setTimeout(() => node.remove(), 200); }, type === "error" ? 4500 : 2400);
}

// ---------------- Eventos ----------------
function bind() {
  el.text.addEventListener("input", () => { updateCounter(); scheduleTranslate(); });
  el.source.addEventListener("change", () => { persistLangs(); onLanguageChange(); });
  el.target.addEventListener("change", () => { persistLangs(); onLanguageChange(); });
  el.swap.addEventListener("click", swapLanguages);
  el.translateBtn.addEventListener("click", () => translate({ force: true }));
  el.clear.addEventListener("click", () => { el.text.value = ""; updateCounter(); inflight?.abort(); resetOutput(); el.text.focus(); });
  el.paste.addEventListener("click", pasteText);
  el.listenSource.addEventListener("click", listenSource);
  el.listenTarget.addEventListener("click", () => current && speak(current.translated_text, current.target_lang, el.listenTarget));
  el.copy.addEventListener("click", () => current && copyText(current.translated_text));
  el.fav.addEventListener("click", toggleFavorite);
  el.share.addEventListener("click", share);

  $$(".nav__item").forEach((b) => b.addEventListener("click", () => goTo(b.dataset.view)));
  $("#theme-toggle").addEventListener("click", () => {
    settings.theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    saveSettings(); applyTheme();
  });
  $$('input[name="theme"]').forEach((r) => r.addEventListener("change", () => { settings.theme = r.value; saveSettings(); applyTheme(); }));

  const optAuto = $("#opt-auto"), optHistory = $("#opt-history"), optRate = $("#opt-rate");
  optAuto.checked = settings.auto; optHistory.checked = settings.history; optRate.value = settings.rate;
  optAuto.addEventListener("change", () => { settings.auto = optAuto.checked; saveSettings(); });
  optHistory.addEventListener("change", () => { settings.history = optHistory.checked; saveSettings(); });
  optRate.addEventListener("input", () => { settings.rate = Number(optRate.value); saveSettings(); });

  $("#clear-history").addEventListener("click", async () => {
    if (!(await confirmDialog("Apagar todo o histórico?", "Essa ação não pode ser desfeita. Os favoritos serão mantidos.", "Apagar tudo"))) return;
    try {
      const { deleted } = await api("/api/history", { method: "DELETE" });
      if (current) current.id = null;
      toast(deleted ? `${deleted} ${deleted === 1 ? "tradução apagada" : "traduções apagadas"}` : "O histórico já estava vazio");
    } catch (err) { toast(err.message, "error"); }
  });

  for (const kind of Object.keys(lists)) {
    const s = lists[kind];
    let t = 0;
    s.search.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => loadList(kind), 300); });
    s.more.addEventListener("click", () => loadList(kind, { append: true }));
    s.lang?.addEventListener("change", () => loadList(kind));
  }

  $$("[data-dialog]").forEach((b) => b.addEventListener("click", () => $(`#${b.dataset.dialog}`).showModal()));

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault(); goTo("translate");
      if (mode === "site") site.form.requestSubmit(); else if (mode === "text") translate({ force: true });
      return;
    }
    if (!e.altKey || e.ctrlKey || e.metaKey) return;
    const actions = {
      KeyS: swapLanguages, KeyC: () => current && copyText(current.translated_text),
      KeyL: () => current && speak(current.translated_text, current.target_lang, el.listenTarget),
      KeyF: toggleFavorite,
      Digit1: () => goTo("translate"), Digit2: () => goTo("history"),
      Digit3: () => goTo("favorites"), Digit4: () => goTo("settings"),
    };
    if (actions[e.code]) { e.preventDefault(); actions[e.code](); }
  });

  if (!("speechSynthesis" in window)) el.listenSource.disabled = true;
  else speechSynthesis.getVoices(); // dispara o carregamento assíncrono das vozes
  if (!navigator.clipboard?.readText) el.paste.hidden = true;

  modeTabs.forEach((tab) => tab.addEventListener("click", () => setMode(tab.dataset.mode)));
  $(".mode-tabs").addEventListener("keydown", (e) => {
    const i = modeTabs.indexOf(document.activeElement);
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (i < 0 || !step) return;
    const next = modeTabs[(i + step + modeTabs.length) % modeTabs.length];
    next.focus(); setMode(next.dataset.mode);
  });

  docs.input.addEventListener("change", () => docs.input.files[0] && uploadDocument(docs.input.files[0]));
  docs.drop.addEventListener("dragover", (e) => { e.preventDefault(); docs.drop.classList.add("is-over"); });
  docs.drop.addEventListener("dragleave", () => docs.drop.classList.remove("is-over"));
  docs.drop.addEventListener("drop", (e) => {
    e.preventDefault(); docs.drop.classList.remove("is-over");
    if (e.dataTransfer.files[0]) uploadDocument(e.dataTransfer.files[0]);
  });

  site.form.addEventListener("submit", translateSite);
  $("#reader-original").addEventListener("change", (e) => site.body.classList.toggle("show-original", e.target.checked));
  $("#reader-copy").addEventListener("click", () => site.data && copyText(
    [site.data.title_translated, ...site.data.blocks.map((b) => b.translated)].filter(Boolean).join("\n\n")));
}

// ---------------- Modos: Texto · Documentos · Sites ----------------
let mode = "text";
const modeTabs = $$(".mode-tabs [role=tab]");

function setMode(next) {
  mode = next;
  modeTabs.forEach((tab) => {
    const on = tab.dataset.mode === next;
    tab.setAttribute("aria-selected", String(on));
    tab.tabIndex = on ? 0 : -1;
  });
  $("#mode-text").hidden = next !== "text";
  $("#mode-docs").hidden = next !== "docs";
  $("#mode-site").hidden = next !== "site";
  $("#text-hint").hidden = next !== "text";
  if (next === "docs") loadJobs();
  else clearTimeout(docs.poll);
}

function onLanguageChange() {
  if (mode === "text") translate();
  else if (mode === "site" && !site.reader.hidden) translateSite();
}

// ---------------- Documentos ----------------
const DOC_EXTS = ["txt", "docx", "pdf", "epub", "html", "htm"];
const DOC_ICONS = { epub: "book-open", pdf: "file-type", docx: "file-text", txt: "file-text", html: "file-code" };
const docs = { input: $("#doc-input"), drop: $("#dropzone"), list: $("#jobs"), poll: 0, maxMb: 10, status: {} };

async function uploadDocument(file) {
  const ext = file.name.split(".").pop().toLowerCase();
  if (!DOC_EXTS.includes(ext)) return toast("Formato não suportado. Use TXT, DOCX, PDF, EPUB ou HTML.", "error");
  if (file.size > docs.maxMb * 1024 * 1024) return toast(`Arquivo grande demais. O limite é ${docs.maxMb} MB.`, "error");
  if (!el.target.value) return toast("Os idiomas ainda não foram carregados.", "error");

  const form = new FormData();
  form.append("file", file);
  form.append("source", el.source.value);
  form.append("target", el.target.value);
  docs.drop.classList.add("is-busy");
  try {
    await api("/api/documents", { method: "POST", body: form, timeout: 180000 });
    toast(`Traduzindo ${file.name}…`);
    loadJobs();
  } catch (err) {
    toast(err.message, "error");
  } finally {
    docs.drop.classList.remove("is-busy");
    docs.input.value = "";
  }
}

async function loadJobs() {
  clearTimeout(docs.poll);
  try {
    const data = await api("/api/documents");
    docs.maxMb = data.max_mb;
    $("#doc-hint").textContent = `TXT, DOCX, PDF, EPUB ou HTML · até ${data.max_mb} MB · ${data.max_chars.toLocaleString("pt-BR")} caracteres`;
    for (const job of data.items) {
      const before = docs.status[job.id];
      if (before && before !== job.status && job.status === "done") toast(`${job.filename} traduzido`, "success");
      if (before && before !== job.status && job.status === "error") toast(`${job.filename}: ${job.error}`, "error");
      docs.status[job.id] = job.status;
    }
    docs.list.replaceChildren(...data.items.map(buildJob));
    lucide.createIcons();
    if (mode === "docs" && data.items.some((j) => j.status === "queued" || j.status === "running")) {
      docs.poll = setTimeout(loadJobs, 1500);
    }
  } catch (err) {
    toast(err.message, "error");
  }
}

function buildJob(job) {
  const node = $("#job-template").content.firstElementChild.cloneNode(true);
  node.dataset.status = job.status;
  $(".job__icon i", node).dataset.lucide = DOC_ICONS[job.format] || "file";
  $(".job__name", node).textContent = job.filename;
  const langsLabel = `${job.source_lang === "auto" ? "Detectado" : langName(job.source_lang)} → ${langName(job.target_lang)}`;
  const chars = job.chars ? ` · ${job.chars.toLocaleString("pt-BR")} caracteres` : "";
  const meta = $(".job__meta", node);
  const bar = $(".job__bar", node);
  if (job.status === "done") meta.textContent = `${langsLabel}${chars}`;
  else if (job.status === "error") { meta.textContent = job.error; meta.classList.add("is-error"); }
  else {
    meta.textContent = job.status === "queued" ? "Na fila…" : `Traduzindo… ${job.progress}%`;
    bar.hidden = false;
    bar.firstElementChild.style.width = `${Math.max(job.progress, 3)}%`;
  }
  const download = $('[data-action="download"]', node);
  if (job.status === "done") {
    download.hidden = false;
    download.href = `/api/documents/${job.id}/download`;
    download.setAttribute("download", job.output_name);
    download.setAttribute("aria-label", `Baixar ${job.output_name}`);
  }
  const del = $('[data-action="delete"]', node);
  if (job.status === "done" || job.status === "error") {
    del.hidden = false;
    del.addEventListener("click", async () => {
      if (!(await confirmDialog("Excluir arquivo?", "O arquivo traduzido será apagado do servidor.", "Excluir"))) return;
      try { await api(`/api/documents/${job.id}`, { method: "DELETE" }); node.remove(); toast("Arquivo excluído"); }
      catch (err) { toast(err.message, "error"); }
    });
  }
  return node;
}

// ---------------- Sites ----------------
const site = {
  form: $("#site-form"), url: $("#site-url"), btn: $("#site-btn"), box: $("#site-result"),
  empty: $("#site-empty"), reader: $("#reader"), body: $("#reader-body"), ctrl: null, data: null,
};

async function translateSite(ev) {
  ev?.preventDefault();
  const url = site.url.value.trim();
  if (!url) return site.url.focus();
  site.ctrl?.abort();
  const ctrl = (site.ctrl = new AbortController());
  site.box.setAttribute("aria-busy", "true");
  site.btn.disabled = true;
  try {
    const data = await api("/api/webpage", {
      method: "POST", signal: ctrl.signal, timeout: 60000,
      body: { url, source: el.source.value, target: el.target.value },
    });
    site.data = data;
    renderReader(data);
  } catch (err) {
    if (err.name !== "AbortError") toast(err.message, "error");
  } finally {
    if (site.ctrl === ctrl) { site.box.setAttribute("aria-busy", "false"); site.btn.disabled = false; }
  }
}

function renderReader(data) {
  const host = new URL(data.url).hostname.replace(/^www\./, "");
  $("#reader-title").textContent = data.title_translated || data.title || host;
  const source = $("#reader-source");
  source.href = data.url;
  source.textContent = host;
  $("#reader-truncated").hidden = !data.truncated;
  site.body.replaceChildren(...data.blocks.map((b) => {
    const row = document.createElement("div");
    row.className = "reader__block";
    row.dataset.tag = /^h[1-6]$/.test(b.tag) ? "heading" : b.tag;
    const tr = document.createElement("p");
    tr.className = "reader__translated";
    tr.lang = data.target_lang;
    tr.textContent = b.translated;
    const orig = document.createElement("p");
    orig.className = "reader__original";
    orig.textContent = b.original;
    row.append(tr, orig);
    return row;
  }));
  site.empty.hidden = true;
  site.reader.hidden = false;
}

// ---------------- Início ----------------
async function init() {
  applyTheme();
  lucide.createIcons();
  bind();
  updateCounter();
  showView(VIEWS[location.hash] || "translate");

  const ok = await loadLanguages();

  // Link compartilhado: ?text=...&sl=...&tl=...
  const params = new URLSearchParams(location.search);
  if (params.has("text")) {
    el.text.value = params.get("text").slice(0, MAX_CHARS);
    if (ok) {
      const sl = params.get("sl");
      el.source.value = sl === "auto" ? "auto" : matchCode(langs.source, sl) || "auto";
      el.target.value = matchCode(langs.target, params.get("tl")) || el.target.value;
    }
    history.replaceState(null, "", location.pathname + location.hash);
    updateCounter();
  }
  if (params.get("mode") === "site") {
    setMode("site");
    site.url.value = params.get("url") || "";
    history.replaceState(null, "", location.pathname + location.hash);
    if (ok && site.url.value) translateSite();
  } else if (ok && el.text.value.trim()) translate();

  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
}

init();
