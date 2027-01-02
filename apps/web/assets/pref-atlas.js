const el = (tag, cls = '', text = '') => {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  return node;
};
function link(url, label, cls = '') {
  const a = el('a', cls, label);
  a.href = url;
  return a;
}
function button(label, fn, cls = '') {
  const b = el('button', cls, label);
  b.type = 'button';
  b.onclick = fn;
  return b;
}
const normalize = text => text.normalize('NFKC').toLowerCase().replace(/[\s・]/g,'')
  .replace(/[ぁ-ゖ]/g, c => String.fromCharCode(c.charCodeAt(0) + 96));
function searchBox(label, update) {
  const box = el('label', 'at-search');
  const input = el('input');
  input.type = 'search';
  input.placeholder = label;
  input.setAttribute('aria-label', label);
  input.oninput = () => update(input.value.trim());
  box.append(input);
  return box;
}
function heading(title, tag) {
  const head = el('div','at-head');
  const line = el('div','at-meta',tag);
  if (window.PrefAtlasTest?.manual) line.append(link('/assets/pref-preview.html', '表示設定', 'at-settings'));
  head.append(line, el('h1','',title));
  return head;
}
function rememberQuery(value, area = '', official = false) {
  const u = new URL(location.href);
  const filters = new URLSearchParams();
  if (value || area || official) filters.set('find', value);
  if (area) filters.set('area', area);
  if (official) filters.set('official', '1');
  u.hash = filters.toString();
  if (u.href !== location.href) history.replaceState(history.state, '', u);
}
const initialQuery = () => new URLSearchParams(location.hash.slice(1)).get('find') || '';
const colors = ['#3a65ae','#3c8274','#7654a8','#b4593f','#326d90','#977019','#b44868'];
// Coordinates in the projection of build_pref_atlas_map.py. Regional frames
// keep outlying islands from shrinking the mainland to a few pixels.
const frames = {
  '全国': [-980,-950,1910,1910],
  '北海道・東北': [15,-930,1030,1070],
  '関東': [12,41,326,326],
  '中部': [-268,-94,510,510],
  '近畿': [-400,167,358,358],
  '中国': [-716,77,454,454],
  '四国': [-570,315,300,300],
  '九州・沖縄': [-960,255,660,660]
};
const labels = [
  [392,-600],[216,-341],[292,-181],[249,-42],[195,-196],[172,-58],[198,59],
  [212,175],[159,139],[87,149],[128,214],[210,270],[138,247],[119,287],
  [98,35],[-64,158],[-122,134],[-160,234],[55,268],[7,197],[-85,254],[28,332],[-54,332],
  [-139,386],[-165,302],[-222,318],[-244,371],[-294,306],[-193,410],[-233,459],
  [-379,284],[-521,326],[-382,338],[-475,362],[-590,390],[-349,458],[-364,410],[-490,471],[-423,523],
  [-674,460],[-748,476],[-798,535],[-673,571],[-600,502],[-618,626],[-704,692],[-1010,1240]
];
function japan(rows, paths, choose) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns,'svg');
  svg.classList.add('at-japan');
  svg.setAttribute('aria-label','都道府県を選択');
  const regions = [...new Set(rows.map(r => r.region))];
  rows.forEach((row,i) => {
    const group = document.createElementNS(ns,'g');
    const shape = document.createElementNS(ns,'path');
    shape.setAttribute('d',paths[row.prefecture]);
    group.style.setProperty('--color',colors[regions.indexOf(row.region)]);
    group.setAttribute('role','button');
    group.setAttribute('aria-label',row.prefecture);
    group.onclick = () => choose(row.prefecture);
    group.onkeydown = e => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        choose(row.prefecture);
      }
    };
    const label = document.createElementNS(ns,'text');
    label.textContent = row.prefecture === '北海道' ? row.prefecture : row.prefecture.slice(0,-1);
    label.setAttribute('x',labels[i][0]);
    label.setAttribute('y',labels[i][1]);
    group.append(shape,label);
    svg.append(group);
    row.tile = group;
  });
  const inset = document.createElementNS(ns,'path');
  inset.classList.add('at-cut');
  svg.append(inset);
  const controls = el('div','at-zoom');
  function zoom(region, activeFilter = '全国') {
    const [x,y,w,h] = frames[region];
    const all = region === '全国';
    svg.setAttribute('viewBox',[x,y,w,h].join(' '));
    svg.style.setProperty('--size',String(w/30)+'px');
    for (const row of rows) {
      const active = all || row.region === region;
      const g = row.tile;
      g.classList.toggle('context', !active);
      g.style.display = !active && region === '九州・沖縄' ? 'none' : '';
      g.setAttribute('tabindex',active ? '0' : '-1');
      g.setAttribute('aria-hidden',String(!active));
      if (row.prefecture === '沖縄県') {
        g.style.display = active ? '' : 'none';
        g.classList.add('okinawa');
        g.setAttribute('transform',all ? 'translate(460 -1930) scale(.9)' : 'translate(-25 -107) scale(.34)');
        const label = g.lastChild;
        label.setAttribute('x',-1250);
        label.setAttribute('y',1160);
        label.style.fontSize = all ? '93px' : '79px';
      }
      g.lastChild.style.display = active && (!all || row.prefecture === '沖縄県') ? '' : 'none';
    }
    inset.setAttribute('d',all ? 'M-964 -556 H-346 L-105 -800 V-935' :
      region === '九州・沖縄' ? 'M-595 267 V377 L-535 411 H-308' : '');
    for (const b of controls.children) b.setAttribute('aria-pressed',String(b.textContent === activeFilter));
  }
  for (const region of Object.keys(frames)) controls.append(button(region,()=>choose(region)));
  zoom('全国');
  const wrap = el('div','at-chart');
  wrap.append(controls,svg);
  return {wrap, zoom};
}
function index(main, [rows, paths]) {
  if (rows.length !== labels.length || !rows.every(r=>paths[r.prefecture])) return;
  const photos = new Map();
  for (const a of main.querySelectorAll('a.prefecture-card-photo')) {
    const img = a.querySelector('img');
    if (img) photos.set(a.pathname.split('/')[2], img);
  }
  function cover(row, match) {
    const ids = Object.keys(row.lids).filter(id => photos.has(id));
    const chosen = ids.find(id => !match || row.lids[id].includes(match));
    if (!chosen) {
      const listed = Object.values(row.lids).some(names => names.includes(match));
      return el('span','at-no-photo',row.planned ? '予定' : listed ? '写真募集中' : '—');
    }
    const img = photos.get(chosen).cloneNode(false);
    img.removeAttribute('data-zukan-image');
    img.sizes = '88px';
    img.alt = '';
    return img;
  }
  const root = el('div','at at-index');
  const head = heading('ご当地ポケモン一覧','47都道府県');
  const fan = el('div','at-fan');
  for (const slug of ['hokkaido','mie','kagawa']) {
    const row = rows.find(r => r.slug === slug);
    if (row) fan.append(cover(row,row.oshi?.pokemon[0]));
  }
  head.append(fan);
  const body = el('div','at-layout');
  const left = el('div','at-directory');
  const side = el('aside','at-side');
  const results = el('div','at-results');
  const filters = el('div','at-filters');
  const counts = el('div','at-total');
  counts.setAttribute('role','status');
  const saved = new URLSearchParams(location.hash.slice(1)).get('area');
  let area = rows.some(r => r.prefecture === saved || r.region === saved) ? saved : '';
  const exactPref = q => rows.find(r => r.prefecture === q || r.prefecture.replace(/[都府県]$/, '') === q);
  const isLocation = q => q && rows.some(r => normalize(r.prefecture).includes(q) || normalize(r.region).includes(q));
  const map = japan(rows, paths, name => {
    if (isLocation(normalize(input.value))) input.value = '';
    area = name === '全国' || name === area ? '' : name;
    render();
    if (Object.hasOwn(frames, name)) return;
    root.scrollIntoView({block:'start'});
    if (matchMedia('(max-width:800px)').matches) {
      side.classList.remove('is-open');
      mapToggle.setAttribute('aria-expanded','false');
      const selected = results.querySelector('.at-place');
      (selected || mapToggle).focus({preventScroll:true});
    }
  });
  const mapToggle = button('日本地図', () => {
    mapToggle.setAttribute('aria-expanded',String(side.classList.toggle('is-open')));
    if (side.classList.contains('is-open')) root.scrollIntoView({block:'start'});
  },'at-map-toggle');
  mapToggle.setAttribute('aria-expanded','false');
  const search = searchBox('都道府県・ポケモン名で探す', value => {
    if (exactPref(normalize(value))) area = '';
    render();
  });
  const input = search.querySelector('input');
  input.value = initialQuery();
  const controls = el('div','at-controls');
  const chip = button('', () => {
    area = '';
    render();
    input.focus();
  }, 'at-area');
  controls.append(search, mapToggle, chip);
  let official = new URLSearchParams(location.hash.slice(1)).get('official') === '1';
  const all = button('すべて 47', () => setSearch(''));
  const stars = button('公式の推しだけ ' + rows.filter(r=>r.oshi).length, () => {
    official = !official;
    render();
  });
  function setSearch(value) {
    official = false;
    area = '';
    input.value = value;
    render();
  }
  filters.append(all,stars,counts);
  const caption = el('p','at-key');
  const focus = el('div','at-focus');
  function spotlight(row) {
    const featured = row.oshi?.pokemon || row.pokemon.slice(0,2);
    const info = el('div');
    info.append(el('strong','',row.prefecture),el('small','',featured.join('・') || '未設置'));
    focus.replaceChildren(cover(row,featured[0]),info);
  }
  for (const row of rows) {
    row.tile.onpointerenter = row.tile.onfocus = () => spotlight(row);
    row.tile.onpointerleave = row.tile.onblur = () => focus.replaceChildren();
  }
  side.append(el('h2','','地図から選ぶ'),map.wrap);
  const clear = button('全47都道府県に戻す', () => setSearch(''),'at-clear');
  side.append(focus,clear,link('https://www.gsi.go.jp/kankyochiri/gm_jpn.html',
    '地球地図日本（国土地理院）を加工・一部離島を省略、沖縄は別枠','at-credit'));
  function render() {
    const q = normalize(input.value);
    const exact = exactPref(q);
    const selected = rows.find(r => r.prefecture === area) || exact;
    const region = rows.find(r => normalize(r.region) === q)?.region;
    map.zoom(selected?.region || area || region || '全国', area || (isLocation(q) ? null : '全国'));
    chip.hidden = !area;
    chip.textContent = area + ' ×';
    chip.setAttribute('aria-label', area + 'の絞り込みを解除');
    input.placeholder = area ? 'ポケモン名で絞り込む' : '都道府県・ポケモン名で探す';
    if (area || q || official || location.hash.startsWith('#find=')) rememberQuery(input.value.trim(), area, official);
    all.setAttribute('aria-pressed',String(!area && !official && !q));
    stars.setAttribute('aria-pressed',String(official));
    clear.hidden = !area && !q && !official;
    let count = 0, total = 0, previous = '';
    const fragment = document.createDocumentFragment();
    for (const row of rows) {
      const favorites = row.oshi?.pokemon || [];
      const names = [...new Set([...favorites,...row.pokemon])];
      const byArea = exact ? row === exact : !q || normalize(row.prefecture).includes(q) || normalize(row.region).includes(q);
      const matches = byArea ? (favorites.length ? favorites : names.slice(0,3)) :
        (official ? favorites : names).filter(n => normalize(n).includes(q));
      row.tile.setAttribute('aria-pressed', String(selected === row));
      const inArea = !area || row.prefecture === area || row.region === area;
      const show = inArea && (byArea || matches.length) && (!official || favorites.length);
      row.tile.classList.toggle('off',!show);
      if (!show) continue;
      count++;
      if (previous !== row.region) {
        previous = row.region;
        fragment.append(el('h2','at-region',row.region));
      }
      const card = el('div','at-row');
      const dest = '/prefectures/' + row.slug + '/' + (byArea ? '' : '#find=' + encodeURIComponent(input.value.trim()));
      const place = link(dest,'','at-place');
      place.dataset.track = 'prefectures_index_table_click';
      place.dataset.destination = row.slug;
      place.append(cover(row,matches[0]),el('strong','',row.prefecture));
      const namesBox = el('div','at-names');
      if (matches.some(n => favorites.includes(n))) {
        const badge = el('small','at-star','★ ' + row.oshi.role);
        namesBox.append(badge);
      }
      for (const name of matches) {
        const slug = row.links[name];
        const item = slug ? link('/pokemon/'+encodeURIComponent(slug)+'/',name) : el('span','',name);
        if (slug) {
          item.dataset.track = 'prefectures_index_pokemon_click';
          item.dataset.destination = slug;
        }
        namesBox.append(item);
      }
      if (!matches.length) namesBox.append(el('span','','未設置'));
      const ids = Object.keys(row.lids).filter(id => row.lids[id].some(n=>matches.includes(n)));
      const number = byArea ? row.count : ids.length;
      total += number;
      const more = link(dest,row.planned ? '予定' : number+'枚','at-more');
      more.setAttribute('aria-label',row.prefecture+'のポケふた '+more.textContent);
      card.append(place,namesBox,more);
      card.onpointerenter = card.onfocusin = () => row.tile.classList.add('highlight');
      card.onpointerleave = card.onfocusout = () => row.tile.classList.remove('highlight');
      fragment.append(card);
      if (!byArea && ids.length) {
        const strip = el('div','at-matching');
        for (const id of ids) {
          const source = photos.get(id);
          if (!source) continue;
          const a = link('/manholes/'+encodeURIComponent(id)+'/','');
          a.setAttribute('aria-label',source.closest('a').getAttribute('aria-label') || row.prefecture+'のふた');
          const thumb = source.cloneNode(false);
          thumb.removeAttribute('data-zukan-image');
          thumb.sizes = '60px';
          a.append(thumb);
          strip.append(a);
        }
        if (strip.childElementCount) fragment.append(strip);
      }
    }
    counts.textContent = q || area ? count + '地域・' + total + '枚' : count + '都道府県';
    caption.textContent = q ? '県名で地図へ、下に並ぶ写真でふたの詳細へ。' : '★ は公式の推し。他の県はふたによく登場するポケモン';
    if (!count) fragment.append(el('p','','該当する県がありません。'),button('条件をクリア',()=>setSearch(''),'at-clear'));
    results.replaceChildren(fragment);
  }
  render();
  left.append(controls,filters,caption,results);
  body.append(left,side);
  root.append(head,body);
  const hero = main.querySelector('.index-hero');
  const table = main.querySelector('.local-pokemon-table');
  hero.before(root);
  hero.hidden = true;
  const oldList = table.closest('.local-pokemon');
  const more = el('details','at-original');
  more.append(el('summary','','公式の出典・従来の一覧表を見る'));
  oldList.before(more);
  more.append(oldList);
  const nav = hero.querySelector('.index-hero-links:last-child');
  if (nav) root.append(nav);
  main.classList.add('atlas-page');
}

function detail(main, region) {
  const target = main.querySelector('#prefecture-map');
  if (!target?.prefectureView) return;
  const {map, points, pins} = target.prefectureView;
  const hero = main.querySelector('.prefecture-hero');
  const section = target.closest('section');
  const root = el('div','at at-detail');
  const head = heading(region+'のポケふた','設置場所ガイド');
  const stage = el('div','at-stage');
  const pane = el('div','at-pane');
  const list = el('div','at-grid');
  const result = el('div','at-total');
  result.setAttribute('role','status');
  const sheet = el('div','at-sheet');
  sheet.hidden = true;
  const tabs = el('div','at-tabs');
  const mapTab = button('地図',()=>view(false));
  const photoTab = button('写真一覧',()=>view(true));
  tabs.append(mapTab,photoTab);
  const tools = el('div','at-tools');
  const search = searchBox('市町村・場所・ポケモンで探す',()=>filter());
  const input = search.querySelector('input');
  input.value = initialQuery();
  const reset = button('全体を表示',()=>{ input.value='';filter(); },'at-clear');
  const line = el('div','at-line');
  line.append(result,reset);
  const nearby = section.querySelector('.nearby-link');
  if (nearby) line.append(nearby);
  const matches = new Map();
  let active = null;
  function picture(p) {
    const src = p.tile_url || p.photo_url;
    if (!src) return el('span','at-no-photo',p.is_preinstall?'予定':'写真募集');
    const img = el('img');
    img.alt = '';
    img.loading = 'lazy';
    img.src = src;
    return img;
  }
  function view(photos) {
    stage.classList.toggle('photos',photos);
    mapTab.setAttribute('aria-pressed',String(!photos));
    photoTab.setAttribute('aria-pressed',String(photos));
    if (!photos) map.invalidateSize({pan:false});
  }
  // Show the map before the browser follows the fragment, even on repeat clicks.
  for (const anchor of main.querySelectorAll('a[href="#prefecture-map"]')) {
    anchor.addEventListener('click', event => {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      if (empty.isConnected) {
        input.value = '';
        filter();
      }
      view(false);
      // Keep the current #find= fragment on a jump within the filtered map.
      if (location.hash.startsWith('#find=')) {
        event.preventDefault();
        target.scrollIntoView({block:'center'});
        target.focus({preventScroll:true});
      }
    });
  }
  function close() {
    if (active) {
      matches.get(active.id).classList.remove('chosen');
      pins.get(active.id).setZIndexOffset(0).getElement()?.classList.remove('at-pin');
    }
    active = null;
    sheet.hidden = true;
    sheet.replaceChildren();
  }
  function choose(p, keyboard = false) {
    close();
    view(false);
    active = p;
    const tile = matches.get(p.id);
    tile.classList.add('chosen');
    pins.get(p.id).setZIndexOffset(2000).getElement()?.classList.add('at-pin');
    if (list.scrollHeight > list.clientHeight && list.clientHeight) {
      list.scrollTop += tile.getBoundingClientRect().top - list.getBoundingClientRect().top - 8;
    }
    const text = el('div','at-selected');
    const detail = link('/manholes/'+encodeURIComponent(p.id)+'/',p.name+' ›');
    const context = {
      contentId: p.id,
      surface: 'atlas_map',
      photoState: p.is_preinstall ? 'preinstall' : (p.photo_url ? 'has_photo' : 'missing')
    };
    Object.assign(detail.dataset,context,{track:'prefecture_manhole_click',destination:p.id});
    text.append(detail,el('small','',p.pokemons.join('・')));
    const visual = link(detail.href,'','at-visual');
    Object.assign(visual.dataset, detail.dataset);
    visual.setAttribute('aria-label',p.name+'の詳細');
    visual.append(picture(p));
    sheet.append(visual,text);
    if (!p.is_preinstall) {
      const route = link('https://www.google.com/maps/dir/?api=1&destination='+encodeURIComponent(p.lat+','+p.lng),'経路案内 ↗','at-route');
      Object.assign(route.dataset,context,{track:'prefecture_google_maps_click',destination:'google_maps'});
      route.target = '_blank';
      route.rel = 'noopener noreferrer';
      sheet.append(route);
      if (p.upload_url) {
        const upload = link(p.upload_url,'写真を投稿','at-upload');
        Object.assign(upload.dataset,context,{track:'prefecture_photo_upload_start',destination:'upload'});
        text.append(upload);
      }
    } else {
      sheet.append(el('small','','設置予定'));
    }
    const dismiss = button('×', () => {
      close();
      (pins.get(p.id).getElement() || target).focus({preventScroll:true});
    },'at-close');
    dismiss.setAttribute('aria-label','選択を解除');
    sheet.append(dismiss);
    sheet.hidden = false;
    if (keyboard) detail.focus({preventScroll:true});
    map.stop();
    const zoom = Math.max(15,map.getZoom());
    const center = map.project([p.lat,p.lng],zoom).add([0,sheet.offsetHeight/2]);
    map.setView(map.unproject(center,zoom),zoom,{animate:false});
    if (matchMedia('(max-width:800px)').matches) {
      tabs.scrollIntoView({block:'nearest'});
      if (stage.getBoundingClientRect().bottom > innerHeight-70) tabs.scrollIntoView({block:'start'});
    }
  }
  for (const p of points) {
    const tile = button('',event=>choose(p,event.detail === 0),'at-tile');
    tile.setAttribute('aria-label',p.name+'を地図で見る');
    tile.append(picture(p),el('strong','',p.name),el('small','',p.pokemons.join('・')));
    if (p.is_preinstall) tile.append(el('small','','設置予定'));
    matches.set(p.id,tile);
    list.append(tile);
    const marker = pins.get(p.id);
    marker.unbindPopup();
    marker.on('click', event => choose(p, event.keyboard));
    // unbindPopup also removes Leaflet's default keyboard activation.
    marker.on('keydown', ({originalEvent}) => {
      if (!['Enter', ' '].includes(originalEvent.key)) return;
      originalEvent.preventDefault();
      if (!originalEvent.repeat) marker.fire('click', {keyboard:true, originalEvent});
    });
  }
  function filter() {
    close();
    const q = normalize(input.value);
    if (q || location.hash.startsWith('#find=')) rememberQuery(input.value.trim());
    const bounds = [];
    for (const p of points) {
      const marker = pins.get(p.id);
      const visible = [region,p.name,...p.pokemons].some(n=>normalize(n).includes(q));
      matches.get(p.id).hidden = !visible;
      if (visible) {
        if (!map.hasLayer(marker)) marker.addTo(map);
        bounds.push([p.lat,p.lng]);
      } else marker.remove();
    }
    list.scrollTop = 0;
    result.textContent = !bounds.length ? '該当なし' : q ? bounds.length+'枚 / 全'+points.length+'枚' : '全'+points.length+'枚';
    if (!bounds.length) {
      view(true);
      list.append(empty);
    } else {
      empty.remove();
      map.fitBounds(bounds,{padding:[34,34],maxZoom:15,animate:false});
    }
  }
  const empty = el('div','at-empty','一致する設置場所がありません。');
  empty.append(button('すべてのふたを見る',()=>{input.value='';view(false);filter();},'at-clear'));
  tools.append(search,tabs);
  stage.append(pane,list);
  root.append(head,tools,line,stage);
  hero.before(root);
  pane.append(target,sheet);
  section.hidden = true;
  const original = el('details','at-original');
  original.append(el('summary','',region+'の紹介・設置枚数と全国順位'));
  hero.before(original);
  original.append(hero);
  main.classList.add('atlas-page');
  view(false);
  filter();
  new ResizeObserver(()=>{
    if (target.offsetWidth) {
      map.invalidateSize({pan:false});
      if (!active) filter();
    }
  }).observe(target);
}
export function start(region, data) {
  const main = document.querySelector('main.page');
  if (!main || main.classList.contains('atlas-page')) return;
  return region ? detail(main,region) : index(main, data);
}
