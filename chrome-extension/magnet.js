// Clicking a magnet: link sends it to DownloadDeck instead of the browser's "open app" prompt.
(() => {
  if (window.__ddMagnet) return;
  window.__ddMagnet = true;
  document.addEventListener("click", async (e) => {
    if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest && e.target.closest('a[href^="magnet:" i]');
    if (!a) return;
    e.preventDefault();               // must happen before any await
    e.stopImmediatePropagation();
    const { enabled = true } = await chrome.storage.sync.get({ enabled: true }).catch(() => ({}));
    if (!enabled) { location.href = a.href; return; }
    chrome.runtime.sendMessage({ type: "grab-file", url: a.href, referrer: location.href }, (res) => {
      if (chrome.runtime.lastError || !res || !res.ok) location.href = a.href;   // fall back to the browser
    });
  }, true);
})();

// Site Grabber: hand the page's links to the background script (covers pages built by JavaScript)
chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg?.type !== "collect-links" || window.top !== window) return;
  const out = new Set();
  const add = (u) => { try { const x = new URL(u, location.href); if (/^https?:$/.test(x.protocol)) out.add(x.href); } catch {} };
  document.querySelectorAll("a[href]").forEach(a => add(a.getAttribute("href")));
  document.querySelectorAll("img[src],video[src],audio[src],source[src],video[poster]").forEach(el => {
    add(el.getAttribute("src") || ""); if (el.getAttribute("poster")) add(el.getAttribute("poster"));
  });
  document.querySelectorAll("img[srcset],source[srcset]").forEach(el =>
    el.getAttribute("srcset").split(",").forEach(p => add(p.trim().split(" ")[0])));
  reply({ links: [...out].slice(0, 5000) });
});
