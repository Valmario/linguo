const input = document.getElementById("base");
const status = document.getElementById("status");

chrome.storage.sync.get({ base: "http://127.0.0.1:5000" }, ({ base }) => (input.value = base));

document.getElementById("save").addEventListener("click", async () => {
  let url;
  try { url = new URL(input.value.trim()); } catch { status.textContent = "Endereço inválido."; return; }
  if (!/^https?:$/.test(url.protocol)) { status.textContent = "Use http:// ou https://."; return; }
  await chrome.storage.sync.set({ base: url.origin });
  status.textContent = "Salvo.";
});
