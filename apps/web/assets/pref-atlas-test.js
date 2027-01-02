(() => {
  const region = document.currentScript.dataset.region;
  const experiment = 'pref_atlas_v2';
  const manualKey = 'pokefuta:atlas:v1';
  const key = 'pokefuta:' + experiment;
  let manual, variant;
  function eligible() {
    const now = Date.now();
    return location.hostname === 'data.pokefuta.com' &&
      now >= Date.parse('2027-01-04T00:00:00+09:00') &&
      now < Date.parse('2027-02-01T00:00:00+09:00');
  }
  try {
    manual = localStorage.getItem(manualKey);
    if (!manual && eligible()) {
      variant = localStorage.getItem(key);
      if (variant !== 'a' && variant !== 'b') {
        variant = Math.random() < 0.5 ? 'a' : 'b';
        localStorage.setItem(key, variant);
      }
    }
  } catch { return; }
  function refresh() {
    try {
      if (manual !== localStorage.getItem(manualKey) ||
          (!manual && Boolean(variant) !== eligible())) location.reload();
    } catch {}
  }
  addEventListener('storage', event => {
    if (!event.key || event.key === manualKey) refresh();
  });
  addEventListener('pageshow', event => {
    if (event.persisted) refresh();
  });
  const surface = region ? 'pref_detail' : 'pref_index';
  window.PrefAtlasTest = {
    manual,
    params: variant ? { pref_experiment: experiment, pref_variant: variant } : {},
    measure() {
      if (variant) window.PokefutaAnalytics.trackEvent('pref_exposure', { surface });
      if (manual === 'on' || variant === 'b') startAtlas();
    }
  };

  function startAtlas() {
    const hasAnchor = () => location.hash && !location.hash.startsWith('#find=');
    if (hasAnchor()) {
      if (variant) document.addEventListener('DOMContentLoaded', () => {
        window.PokefutaAnalytics?.trackEvent('pref_atlas_fallback', { surface });
      }, { once:true });
      return;
    }

    // Avoid showing the static main and then shifting its contents under the reader.
    // Keep navigation visible and cap the wait, even if parsing stalls.
    const limit = 1500;
    const deadline = performance.now() + limit;
    const pending = document.createElement('style');
    pending.textContent = `
      main.page > :not(.breadcrumb) { visibility:hidden !important }
      #atlas-status { position:fixed; top:25vh;
        left:0; right:0; text-align:center; color:#244e51; font-size:16px }
    `;
    const status = document.createElement('div');
    status.id = 'atlas-status';
    status.setAttribute('role', 'status');
    const listeners = new AbortController();
    let timer;
    const cancel = new Promise((_, reject) => {
      timer = setTimeout(reject, limit);
      for (const type of ['pointerdown', 'click', 'keydown', 'input', 'wheel', 'touchstart']) {
        document.addEventListener(type, () => reject(), {
          capture: true, passive: true, signal: listeners.signal
        });
      }
    });
    const ready = new Promise(resolve => document.addEventListener('DOMContentLoaded', resolve, { once:true }));
    const css = document.createElement('link');
    css.rel = 'stylesheet';
    css.href = '/assets/pref-atlas.css?v=2';
    const styles = new Promise((resolve, reject) => {
      css.onload = resolve;
      css.onerror = reject;
      document.head.append(css);
    });
    const data = region ? null : Promise.all(['/prefectures/atlas.json','/assets/pref-atlas-map.json']
      .map(url => fetch(url).then(r => r.json())));
    const resources = Promise.all([import('/assets/pref-atlas.js?v=2'), styles, data]);
    document.head.append(pending);
    document.body.append(status);
    status.textContent = '地図を準備しています…';
    Promise.race([Promise.all([ready, resources]), cancel])
      .then(([, [atlas, , rows]]) => {
        if (performance.now() >= deadline || hasAnchor()) {
          throw new Error('Keep static page');
        }
        atlas.start(region, rows);
        if (!document.querySelector('main.atlas-page')) throw new Error('Atlas unavailable');
      })
      .finally(() => {
        clearTimeout(timer);
        listeners.abort();
        status.remove();
        pending.remove();
      })
      .then(() => {
        if (!variant) return;
        function reportVisible() {
          if (document.visibilityState !== 'visible') return;
          document.removeEventListener('visibilitychange', reportVisible);
          window.PokefutaAnalytics?.trackEvent('pref_atlas_shown', { surface });
        }
        document.addEventListener('visibilitychange', reportVisible);
        reportVisible();
      }, () => {
        if (variant) window.PokefutaAnalytics?.trackEvent('pref_atlas_fallback', { surface });
      });
  }
})();
