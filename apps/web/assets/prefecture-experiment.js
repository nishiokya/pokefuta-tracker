// 生成時に対象ページの head に埋め込む。JS・保存領域が使えない場合は静的な A。
(function () {
  'use strict';
  const surface = document.currentScript.dataset.surface;
  const experiment = 'pref_' + surface + '_v1';
  const key = 'pokefuta:' + experiment;
  const preview = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)
    && new URLSearchParams(location.search).get('pref_variant');
  let variant;
  if (preview === 'a' || preview === 'b') {
    variant = preview;
  } else {
    // 更新前の HTML も集計期間の終了時に A に戻す。
    if (surface === 'detail' && Date.now() >= Date.parse('__DETAIL_END__')) return;
    try {
      variant = localStorage.getItem(key);
      if (variant !== 'a' && variant !== 'b') {
        variant = Math.random() < 0.5 ? 'a' : 'b';
        localStorage.setItem(key, variant);
      }
    } catch {
      return;
    }
  }

  const root = document.documentElement;
  let ready = false;
  // HTML が途中で切れても表示を戻す。低速な B だけを集計から落とさないよう
  // タイムアウトまでに本文が届かなければ、どちらの群も比較対象外にする。
  let expired = false;
  const timeout = setTimeout(() => {
    expired = true;
    root.classList.remove('pref-pending');
  }, 2000);
  if (variant === 'b') {
    root.classList.add('pref-pending');
  }

  function photoIndex(main, covers) {
    const hero = main.querySelector('.index-hero');
    const nav = hero.querySelector('.region-jump-nav');
    const links = hero.querySelector('.index-hero-links:not(.index-hero-links--local)');
    const local = hero.querySelector('[data-destination="local_pokemon"]');
    local.className = 'local-link';
    local.textContent = 'ご当地ポケモン一覧 ↓';
    const title = hero.querySelector('h1');
    title.textContent = '都道府県から探す';
    hero.replaceChildren(title, local);
    hero.after(nav);
    const table = main.querySelector('.local-pokemon');
    main.querySelector('footer').before(table, links);
    // 広告は動かさず、地方別の目次を広告の前へ。
    let previous = nav;
    for (const section of main.querySelectorAll('section[aria-labelledby^="region-"]')) {
      previous.after(section);
      previous = section;
    }

    for (const card of main.querySelectorAll('.prefecture-card')) {
      const link = card.querySelector('.prefecture-card-main');
      const gallery = card.querySelector('.prefecture-card-gallery');
      const cover = document.createElement('span');
      cover.className = 'prefecture-cover';
      const photo = gallery.children[covers[card.dataset.destination]]?.querySelector('img');
      if (photo) {
        const image = photo.cloneNode(false);
        image.removeAttribute('data-zukan-image');
        image.sizes = '(max-width: 600px) 32vw, 156px';
        image.alt = '';
        cover.append(image);
      } else {
        cover.textContent = gallery.querySelector('.prefecture-card-photo-needed') ? '写真募集中' : '設置予定';
      }
      link.append(cover);
      // 展開操作を従来の「県クリック」に混ぜない。
      link.dataset.track = card.dataset.track;
      link.dataset.destination = card.dataset.destination;
      delete card.dataset.track;
      link.querySelector('.prefecture-complete-badge, .prefecture-remaining-badge')?.remove();
      const details = document.createElement('details');
      const summary = document.createElement('summary');
      summary.append(link.querySelector('.count-badge'));
      summary.setAttribute('aria-label', link.querySelector('.prefecture-card-name').textContent
        + 'のポケふた' + summary.textContent + 'と地域情報');
      details.append(summary);
      while (link.nextElementSibling) details.append(link.nextElementSibling);
      card.append(details);
    }
  }

  function directionLink(link) {
    const url = new URL(link.href);
    const coords = url.searchParams.get('query');
    if (url.pathname !== '/maps/search/' || !coords) return;
    url.pathname = '/maps/dir/';
    url.searchParams.delete('query');
    url.searchParams.set('destination', coords);
    link.href = url.href;
  }

  function addNextStops(main, nearby) {
    const cards = new Map();
    for (const card of main.querySelectorAll('.manhole-card')) {
      const link = card.querySelector('[data-track="prefecture_google_maps_click"]');
      if (!link || !nearby[card.dataset.manholeId]) continue;
      cards.set(card.dataset.manholeId, {
        name: card.querySelector('.manhole-copy strong').textContent,
        coords: new URL(link.href).searchParams.get('destination')
      });
    }
    if (cards.size < 2) return;
    const section = document.createElement('section');
    section.className = 'visit-guide next-stops';
    section.setAttribute('aria-labelledby', 'next-stops-heading');
    section.innerHTML = '<h2 id="next-stops-heading">次に回るポケふたを探す</h2>' +
      '<label for="route-start">出発するポケふた</label><select id="route-start"></select>' +
      '<ul aria-live="polite"></ul><p>直線距離が近い順に表示しています。道路や航路によって移動距離は変わります。経路と所要時間はGoogleマップで確認してください。</p>';
    const select = section.querySelector('select');
    const list = section.querySelector('ul');
    for (const [id, stop] of cards) select.add(new Option(stop.name, id));
    function update() {
      const start = cards.get(select.value);
      list.replaceChildren();
      for (const [id, meters] of nearby[select.value]) {
        const stop = cards.get(id);
        if (!stop) continue;
        const item = document.createElement('li');
        const photo = document.createElement('a');
        photo.href = '#manhole-' + encodeURIComponent(id);
        photo.textContent = stop.name;
        const distance = document.createElement('small');
        distance.textContent = '直線 約' + (meters < 1000 ? meters + 'm' : (meters / 1000).toFixed(1) + 'km');
        photo.append(distance);
        const route = document.createElement('a');
        route.href = 'https://www.google.com/maps/dir/?' +
          new URLSearchParams({ api: '1', origin: start.coords, destination: stop.coords });
        route.target = '_blank';
        route.rel = 'noopener noreferrer';
        route.textContent = '経路案内';
        route.setAttribute('aria-label', stop.name + 'までの経路案内');
        Object.assign(route.dataset, { track: 'prefecture_google_maps_click', surface: 'next_stops',
          destination: 'google_maps', contentId: id });
        item.append(photo, route);
        list.append(item);
      }
    }
    select.addEventListener('change', update);
    update();
    main.querySelector('[aria-labelledby="map-heading"]').after(section);
  }

  function addCities(main) {
    const template = document.getElementById('pref-photo-links');
    if (!template) return;
    const cities = template.content.querySelector('#pref-cities');
    const original = main.querySelector('[aria-labelledby="municipality-heading"] > ul');
    if (original) {
      // 市区町村の専用ページがある場合は、写真へのリンクとは別に残す。
      const guides = original.querySelectorAll('a');
      if (guides.length) {
        const related = document.createElement('div');
        related.className = 'related-links';
        related.append('市区町村ガイド', ...guides);
        original.after(related);
      }
      original.replaceWith(cities);
    } else {
      main.querySelector('#manhole-list').before(cities);
    }
    return cities;
  }

  function photoDetail(main, data) {
    for (const link of main.querySelectorAll('.hero-photos a')) {
      const label = document.createElement('span');
      label.textContent = data.places[link.dataset.contentId] || '';
      link.append(label);
    }
    for (const link of main.querySelectorAll('.manhole-actions [data-track="prefecture_google_maps_click"]')) {
      if (!link.closest('.manhole-card').querySelector('.manhole-preinstall-badge')) directionLink(link);
    }
    if (Object.keys(data.nearby).length) addNextStops(main, data.nearby);
    const cities = addCities(main);
    const actions = main.querySelector('.hero-actions');
    const icons = {
      map: 'M2 5l7-3 6 3 7-3v17l-7 3-6-3-7 3z M9 2v17 M15 5v17',
      photos: 'M3 6h5l2-3h4l2 3h5v14H3z M16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
      route: 'M8 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0 M8 5h9a3.5 3.5 0 0 1 0 7H7a3.5 3.5 0 0 0 0 7h14 M17 15l4 4-4 4',
      cities: 'M3 21V4h11v17 M14 10h7v11H3 M7 8h3 M7 12h3 M7 16h3 M17 14h1 M17 17h1'
    };
    function addAction(key, text, target, link = document.createElement('a')) {
      if (!link.parentNode) {
        link.className = 'button tertiary';
        link.href = '#' + target;
        Object.assign(link.dataset, { track: 'prefecture_guide_click', destination: key, surface: 'prefecture_hero' });
        actions.append(link);
      }
      link.innerHTML = '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="' + icons[key] + '"/></svg>';
      link.append(text);
      return link;
    }
    addAction('map', '地図で探す', 'prefecture-map', actions.querySelector('a'));
    addAction('photos', '写真を見る', 'manhole-list');
    const route = main.querySelector('#visit-duration-heading, #trip-links-heading, #visit-guide-heading, #next-stops-heading');
    if (route) {
      const timed = main.querySelector('#visit-duration-heading, [aria-labelledby="trip-links-heading"] a small');
      addAction('route', timed ? '回り方・所要時間' : '回り方を探す', route.id);
    }
    if (cities) {
      const show = () => { cities.open = true; };
      addAction('cities', '市区町村から探す', cities.id).addEventListener('click', show);
      if (location.hash === '#pref-cities') show();
    }
    main.querySelector('.map-note').textContent = 'ピンを選ぶと、設置場所や行き方を確認できます。';
  }

  function render(data) {
    clearTimeout(timeout);
    if (expired) return;
    if (variant === 'b') {
      try {
        const main = document.querySelector('main.page');
        if (surface === 'index') photoIndex(main, data);
        else photoDetail(main, data);
        document.getElementById('pref-photo-style').media = 'all';
      } finally {
        root.classList.remove('pref-pending');
      }
    }
    root.dataset.prefVariant = variant;
    ready = true;
  }

  function measure(analytics) {
    if (!ready || preview || !analytics.enabled) return;
    analytics.setContext({ pref_experiment: experiment, pref_variant: variant });
    function expose() {
      if (document.visibilityState !== 'visible') return;
      document.removeEventListener('visibilitychange', expose);
      analytics.trackEvent('pref_exposure', { surface: surface });
    }
    document.addEventListener('visibilitychange', expose);
    expose();
    // 既存のカード全体のイベントには写真展開も含まれるため、実際のリンク先で判別する。
    const main = document.querySelector('main.page');
    main.addEventListener('click', (event) => {
      const link = event.target.closest('a[href]');
      if (!link || link.origin !== location.origin) return;
      const toPref = /^\/prefectures\/[a-z-]+\/$/.test(link.pathname);
      const toLid = /^\/manholes\/[^/]+\/$/.test(link.pathname);
      if (toLid || (surface === 'index' && toPref)) {
        analytics.trackEvent(toLid ? 'pref_lid_click' : 'pref_detail_click', { surface: surface });
      }
    });
    main.addEventListener('toggle', (event) => {
      if (event.target.open && event.target.matches('.prefecture-card details')) {
        analytics.trackEvent('pref_gallery_open', { surface: surface });
      }
    }, true);
  }
  window.PrefTest = { render, measure };
})();
