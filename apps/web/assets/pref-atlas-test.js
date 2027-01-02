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
    }
  };
  if (manual !== 'on' && variant !== 'b') return;

  // Keep the static page usable if the interactive resources fail.
  const css = document.createElement('link');
  css.rel = 'stylesheet';
  css.href = '/assets/pref-atlas.css?v=2';
  const styles = new Promise((resolve, reject) => {
    css.onload = resolve;
    css.onerror = reject;
    document.head.append(css);
  });
  const ready = new Promise(resolve => document.addEventListener('DOMContentLoaded', resolve, { once:true }));
  const data = region ? null : Promise.all(['/prefectures/atlas.json','/assets/pref-atlas-map.json']
    .map(url => fetch(url).then(r => r.json())));
  const resources = Promise.all([import('/assets/pref-atlas.js?v=2'), styles, data]);
  const deadline = performance.now() + 4000;
  const listeners = new AbortController();
  let interacted = false;
  for (const type of ['pointerdown', 'click', 'keydown', 'input', 'wheel', 'touchstart']) {
    document.addEventListener(type, () => { interacted = true; }, {
      capture: true, passive: true, signal: listeners.signal
    });
  }
  let timer;
  const timeout = new Promise((_, reject) => { timer = setTimeout(reject, 4000); });
  Promise.race([Promise.all([ready, resources]), timeout])
    .finally(() => {
      clearTimeout(timer);
      listeners.abort();
    })
    .then(([, [atlas, , rows]]) => {
      if (interacted || performance.now() >= deadline || location.hash === '#local-pokemon-heading') {
        throw new Error('Keep static page');
      }
      atlas.start(region, rows);
      if (!document.querySelector('main.atlas-page')) throw new Error('Atlas unavailable');
    }).catch(async () => {
      await ready;
      if (variant) window.PokefutaAnalytics?.trackEvent('pref_atlas_fallback', { surface });
    });
})();
