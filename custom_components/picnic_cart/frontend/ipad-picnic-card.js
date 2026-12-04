// Picnic-Warenkorb für das Dashboard "iPad Neu". Lädt nur, wenn die Karte sichtbar wird.
const euro = c => Number.isFinite(c) ? (c / 100).toLocaleString('de-DE', {style: 'currency', currency: 'EUR'}) : '';
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
};
const CSS = `
:host{display:block;color:var(--ipn-text,rgba(255,255,255,.92))}
.card{padding:18px;border-radius:24px;background:var(--ipn-glass,rgba(255,255,255,.13));
  border:1px solid var(--ipn-border,rgba(255,255,255,.26));
  box-shadow:var(--ipn-shadow,0 10px 30px rgba(10,16,40,.22),inset 0 1px 0 rgba(255,255,255,.28))}
.head,.row,.search{display:flex;align-items:center;gap:12px}
.title{flex:1;min-width:0}.title b{font-size:20px;display:block}.sub{font-size:13px;opacity:.75}
.total{font-size:22px;font-weight:700;white-space:nowrap}
button,input{font:inherit;color:inherit;border:1px solid var(--ipn-border,rgba(255,255,255,.26));
  background:var(--ipn-fill,rgba(255,255,255,.13));border-radius:14px;min-height:44px;box-sizing:border-box}
button{min-width:44px;padding:0 14px;font-weight:700;cursor:pointer;touch-action:manipulation}
button:active{background:var(--ipn-on,rgba(255,255,255,.85));color:var(--ipn-on-text,#4b5254)}
button:disabled{opacity:.4;cursor:default}
input{flex:1;min-width:0;padding:0 14px;font-size:16px;outline:none}
input::placeholder{color:inherit;opacity:.6}
.search,.favs{margin-top:14px}.favs{display:flex;flex-wrap:wrap;gap:8px}.favs:empty{display:none}
.list{display:flex;flex-direction:column;gap:8px;margin-top:12px;max-height:var(--picnic-max,52vh);overflow:auto}
.results{max-height:34vh}.results:empty{display:none}
.row{padding:8px 10px;border-radius:18px;background:var(--ipn-fill,rgba(255,255,255,.13))}
.row img,.noimg{width:48px;height:48px;border-radius:12px;background:#fff;object-fit:contain;flex:none}
.info{flex:1;min-width:0}.name{font-weight:700;font-size:14px;line-height:1.25}
.price{font-weight:700;white-space:nowrap;font-size:14px}.qty{min-width:22px;text-align:center;font-weight:700}
.warn{color:var(--ipn-warn,#ffd43b)}.msg{margin-top:12px;font-size:14px}.msg:empty{display:none}
.busy .list{opacity:.6}
.when{font-size:19px;font-weight:700;margin-top:4px}
.tabs{display:flex;gap:8px;margin-top:14px}.tabs button{flex:1}
button[aria-selected="true"]{background:var(--ipn-on,rgba(255,255,255,.85));color:var(--ipn-on-text,#4b5254)}
[hidden]{display:none!important}
button.on{color:var(--ipn-warn,#ffd43b)}button.rec{background:var(--ipn-bad,#e5484d);color:#fff}
@media (max-width:520px){.row{flex-wrap:wrap}.info{flex-basis:60%}}
`;

class IpadPicnicCard extends HTMLElement {
  setConfig(config) {
    this._favIds = this._favIds || new Set();
    this._config = config || {};
    if (!this.shadowRoot) this._build();
    this._renderFavorites();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._findSpeechPipeline();
    if (first && this._visible) this._load(false);
  }

  getCardSize() { return 8; }
  static getStubConfig() { return {}; }

  connectedCallback() {
    // Abruf nur beim Sichtbarwerden, kein Timer.
    this._observer = new IntersectionObserver(entries => {
      const visible = entries[entries.length - 1].isIntersecting;
      if (visible && !this._visible) { this._visible = true; this._load(false); }
      else if (!visible) this._visible = false;
    });
    this._observer.observe(this);
  }

  disconnectedCallback() {
    this._stopListening();
    if (this._observer) this._observer.disconnect();
    this._visible = false;
  }

  _build() {
    const root = this.attachShadow({mode: 'open'});
    root.appendChild(el('style', null, CSS));
    const card = el('div', 'card');
    const head = el('div', 'head');
    const title = el('div', 'title');
    title.append(el('b', null, this._config.title || 'Picnic Warenkorb'), this._sub = el('div', 'sub', 'Noch nicht geladen'));
    this._total = el('div', 'total');
    this._refresh = el('button', null, '↻');
    this._refresh.setAttribute('aria-label', 'Aktualisieren');
    this._refresh.onclick = () => this._load(true);
    head.append(title, this._total, this._refresh);

    const form = el('form', 'search');
    this._input = el('input');
    this._input.placeholder = 'Artikel suchen …';
    this._input.type = 'search';
    const go = el('button', null, 'Suchen');
    go.type = 'submit';
    this._close = el('button', null, '✕');
    this._close.type = 'button';
    this._close.hidden = true;
    this._close.setAttribute('aria-label', 'Suche schließen');
    this._close.onclick = () => this._clearSearch();
    this._mic = el('button', null, '🎤');
    this._mic.type = 'button';
    this._mic.setAttribute('aria-label', 'Spracheingabe');
    this._mic.onclick = () => this._listen();
    form.append(this._input, this._mic, go, this._close);
    form.onsubmit = e => { e.preventDefault(); this._search(); };

    this._favs = el('div', 'favs');
    this._msg = el('div', 'msg warn');
    this._results = el('div', 'list results');
    this._list = el('div', 'list');
    const tabs = el('div', 'tabs');
    tabs.setAttribute('role', 'tablist');
    const tab = (name, text) => {
      const b = el('button', null, text);
      b.type = 'button';
      b.setAttribute('role', 'tab');
      b.onclick = () => this._select(name);
      tabs.append(b);
      return b;
    };
    this._tabs = {cart: tab('cart', 'Warenkorb'), order: tab('order', 'Letzte Lieferung')};
    this._cartView = el('div');
    this._cartView.append(form, this._favs, this._results, this._list);
    this._order = el('div', 'list');
    card.append(head, tabs, this._msg, this._cartView, this._order);
    this._showTab('cart');
    root.appendChild(card);
    this._card = card;
  }

  _renderFavorites() {
    this._favs.replaceChildren(...(this._config.favorites || []).map(f => {
      const b = el('button', null, `+ ${f.count > 1 ? f.count + '× ' : ''}${f.name}`);
      b.onclick = () => this._change('add_product', f.id, f.count || 1);
      return b;
    }));
  }

  async _call(service, data) {
    const res = await this._hass.callWS({type: 'call_service', domain: 'picnic_cart', service,
      service_data: data, return_response: true});
    return res.response;
  }

  async _run(task) {
    if (!this._hass || this._busy) return;
    this._busy = true;
    this._card.classList.add('busy');
    this._card.querySelectorAll('button').forEach(b => b.disabled = true);
    this._msg.textContent = '';
    try { await task(); }
    catch (err) { this._msg.textContent = (err && err.message) || 'Das hat nicht geklappt.'; }
    finally {
      this._busy = false;
      this._card.classList.remove('busy');
      this._card.querySelectorAll('button').forEach(b => b.disabled = b.dataset.locked === '1');
    }
  }

  _load(force) {
    // Lädt nur den sichtbaren Reiter.
    return this._run(async () => {
      if (this._tab === 'order') this._showOrder(await this._call('get_deliveries', {}));
      else {
        this._showCart(await this._call('get_cart', {force}));
        // Beschriftung des zweiten Reiters; ein Fehler hier stört den Korb nicht.
        try { this._labelOrder((await this._call('get_delivery_state', {})).open); }
        catch (err) { /* alte Beschriftung bleibt */ }
      }
    });
  }

  _labelOrder(open) {
    this._tabs.order.textContent = open ? 'Aktuelle Lieferung' : 'Letzte Lieferung';
  }

  _change(service, id, count) {
    return this._run(async () => this._showCart(await this._call(service, {product_id: id, count})));
  }

  _keyboardHint(reason) {
    this._input.focus();
    this._msg.textContent = `${reason} Nutze das Mikrofon auf der Tastatur und tippe auf „Suchen“.`;
  }

  async _findSpeechPipeline() {
    // Assist-Pipeline mit Spracherkennung merken; die bevorzugte hat Vorrang.
    try {
      const res = await this._hass.callWS({type: 'assist_pipeline/pipeline/list'});
      const usable = (res.pipelines || []).filter(p => p.stt_engine);
      const pick = usable.find(p => p.id === res.preferred_pipeline && (p.language || '').startsWith('de'))
        || usable.find(p => (p.language || '').startsWith('de'));
      this._pipeline = pick ? pick.id : null;
    } catch (err) { this._pipeline = null; }
  }

  async _record() {
    // Aufnahme in der Karte, Erkennung durch Home Assistant (Assist, nur Sprache zu Text).
    const Context = window.AudioContext || window.webkitAudioContext;
    const session = this._session = {chunks: [], handler: null, heard: false, quiet: 0, length: 0, sent: false};
    const active = () => this._session === session;
    const fail = text => { if (active()) { this._stopListening(); this._keyboardHint(text); } };
    this._mic.classList.add('rec');
    this._msg.textContent = 'Mikrofon wird gestartet …';
    try {
      session.context = new Context();  // direkt beim Antippen, sonst bleibt iOS stumm
      session.context.resume();
      const stream = await navigator.mediaDevices.getUserMedia({audio: true});
      if (!active()) return stream.getTracks().forEach(t => t.stop());
      session.stream = stream;
      const connection = this._hass.connection;
      const send = bytes => {
        const frame = new Uint8Array(bytes.length + 1);
        frame[0] = session.handler;
        frame.set(bytes, 1);
        connection.socket.send(frame);
      };
      session.finish = () => {
        if (session.sent || session.handler === null) return;
        session.sent = true;
        send(new Uint8Array(0));
        this._releaseAudio(session);
        this._mic.classList.remove('rec');
        this._msg.textContent = 'Erkenne …';
        session.timer = setTimeout(() => fail('Keine Antwort von der Spracherkennung.'), 45000);
      };
      const source = session.context.createMediaStreamSource(stream);
      const node = session.context.createScriptProcessor(4096, 1, 1);
      session.nodes = [source, node];
      node.onaudioprocess = e => {
        if (!active() || session.sent) return;
        const input = e.inputBuffer.getChannelData(0);
        const pcm = new Int16Array(input.length);
        let sum = 0;
        for (let i = 0; i < input.length; i++) {
          const v = Math.max(-1, Math.min(1, input[i]));
          pcm[i] = v * 32767;
          sum += v * v;
        }
        const seconds = input.length / session.context.sampleRate;
        session.length += seconds;
        if (Math.sqrt(sum / input.length) > 0.02) { session.heard = true; session.quiet = 0; }
        else session.quiet += seconds;
        session.chunks.push(new Uint8Array(pcm.buffer));
        if (session.handler !== null) session.chunks.splice(0).forEach(send);
        // Ende nach kurzer Sprechpause, spätestens nach 10 Sekunden.
        if ((session.heard && session.quiet > 1.3) || (!session.heard && session.length > 6) || session.length > 10) session.finish();
      };
      source.connect(node);
      node.connect(session.context.destination);
      this._msg.textContent = 'Ich höre zu …';
      const unsubscribe = await connection.subscribeMessage(event => {
        if (!active()) return;
        const data = event.data || {};
        if (event.type === 'run-start') {
          session.handler = data.runner_data.stt_binary_handler_id;
          session.chunks.splice(0).forEach(send);
        } else if (event.type === 'stt-vad-end') session.finish();
        else if (event.type === 'stt-end') {
          const text = ((data.stt_output || {}).text || '').trim().replace(/[.!?]+$/, '');
          this._stopListening();
          if (!text) { this._msg.textContent = 'Nichts verstanden, bitte nochmal.'; return; }
          this._input.value = text;
          this._msg.textContent = '';
          this._search();
        } else if (event.type === 'error') {
          if (data.code === 'stt-no-text-recognized') {
            this._stopListening();
            this._msg.textContent = 'Nichts verstanden, bitte nochmal.';
          } else fail(`Spracherkennung fehlgeschlagen (${data.code}).`);
        }
      }, {type: 'assist_pipeline/run', start_stage: 'stt', end_stage: 'stt', pipeline: this._pipeline,
        input: {sample_rate: Math.round(session.context.sampleRate)}, timeout: 30}, {resubscribe: false});
      session.unsubscribe = unsubscribe;
      if (!active()) this._release(session);
    } catch (err) {
      fail(`Aufnahme nicht möglich (${(err && (err.name || err.code)) || 'unbekannt'}).`);
    }
  }

  _releaseAudio(session) {
    if (session.nodes) { session.nodes[1].onaudioprocess = null; session.nodes.forEach(n => n.disconnect()); session.nodes = null; }
    if (session.stream) { session.stream.getTracks().forEach(t => t.stop()); session.stream = null; }
    if (session.context) { session.context.close(); session.context = null; }
  }

  _release(session) {
    clearTimeout(session.timer);
    this._releaseAudio(session);
    if (session.unsubscribe) {
      const unsubscribe = session.unsubscribe;
      session.unsubscribe = null;
      Promise.resolve(unsubscribe()).catch(() => {});  // Lauf ist oft schon beendet
    }
  }

  _stopListening() {
    const session = this._session;
    this._session = null;
    if (session) this._release(session);
    const rec = this._rec;
    this._rec = null;
    if (rec) rec.abort();
    if (this._mic) this._mic.classList.remove('rec');
  }

  _listen() {
    if (this._session) {
      // Zweites Antippen: Aufnahme sofort auswerten, sonst abbrechen.
      if (this._session.sent || !this._session.finish || this._session.handler === null) {
        this._stopListening();
        this._msg.textContent = '';
        return;
      }
      return this._session.finish();
    }
    if (this._rec) return this._stopListening();
    const media = navigator.mediaDevices && navigator.mediaDevices.getUserMedia;
    if (this._pipeline && media && this._hass.connection) return this._record();
    this._findSpeechPipeline();  // falls inzwischen eingerichtet
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) return this._keyboardHint('Spracherkennung ist hier nicht verfügbar.');
    const rec = new Recognition();
    rec.lang = 'de-DE';
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    let heard = false;
    rec.onresult = e => {
      heard = true;
      this._input.value = e.results[0][0].transcript.trim();
      this._stopListening();
      this._search();
    };
    rec.onerror = e => {
      if (this._rec !== rec) return;
      this._stopListening();
      this._keyboardHint(`Spracherkennung fehlgeschlagen (${e.error}).`);
    };
    rec.onend = () => {
      if (this._rec !== rec) return;
      this._stopListening();
      if (!heard) this._msg.textContent = 'Nichts verstanden, bitte nochmal.';
    };
    this._rec = rec;
    this._mic.classList.add('rec');
    this._msg.textContent = 'Ich höre zu …';
    try { rec.start(); }
    catch (err) { this._stopListening(); this._keyboardHint('Mikrofon ließ sich nicht starten.'); }
  }

  _star(item, keyword) {
    const b = el('button', 'star');
    b.type = 'button';
    b.dataset.id = item.id;
    this._paintStar(b, this._favIds.has(item.id));
    b.onclick = () => this._run(async () => {
      const favorite = !this._favIds.has(item.id);
      const res = await this._call('set_favorite', {product_id: item.id, favorite,
        name: item.name, unit: item.unit || null, image_id: item.image_id || null, keyword: keyword || null});
      this._setFavorites(res.favorite_ids);
    });
    return b;
  }

  _paintStar(b, on) {
    b.textContent = on ? '★' : '☆';
    b.classList.toggle('on', on);
    b.setAttribute('aria-label', on ? 'Stammartikel entfernen' : 'Als Stammartikel merken');
  }

  _setFavorites(ids) {
    this._favIds = new Set(ids || []);
    this.shadowRoot.querySelectorAll('button.star').forEach(b => this._paintStar(b, this._favIds.has(b.dataset.id)));
  }

  _showTab(name) {
    this._tab = name;
    for (const [key, b] of Object.entries(this._tabs)) b.setAttribute('aria-selected', String(key === name));
    this._cartView.hidden = name !== 'cart';
    this._order.hidden = name !== 'order';
    this._total.hidden = this._sub.hidden = name !== 'cart';
  }

  _select(name) {
    if (this._busy) return;
    this._stopListening();
    this._showTab(name);
    return this._load(false);
  }

  _showOrder(res) {
    this._labelOrder(res.deliveries.some(d => d.status !== 'COMPLETED'));
    this._setFavorites(res.favorite_ids);
    const clock = iso => new Date(iso).toLocaleTimeString('de-DE', {hour: '2-digit', minute: '2-digit'});
    const day = (iso, relative) => {
      const date = new Date(iso);
      const text = date.toLocaleDateString('de-DE', {weekday: 'long', day: 'numeric', month: 'long'});
      if (!relative) return text;
      const midnight = d => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
      const diff = Math.round((midnight(date) - midnight(new Date())) / 86400000);
      return diff === 0 ? `Heute, ${text}` : diff === 1 ? `Morgen, ${text}` : text;
    };
    const nodes = [];
    for (const d of res.deliveries) {
      const open = d.status !== 'COMPLETED';
      const eta = open && d.eta_start && d.eta_end;
      const start = eta ? d.eta_start : d.window_start, end = eta ? d.eta_end : d.window_end;
      const kind = open ? 'Aktuelle Lieferung' : 'Letzte Lieferung';
      nodes.push(el('div', 'sub', `${kind} · ${euro(d.total)} · ${eta ? 'Voraussichtliche Ankunft' : 'Lieferfenster'}`),
        el('div', 'when', start && end ? `${day(start, open)} · ${clock(start)}–${clock(end)}` : 'Lieferzeit unbekannt'));
      const all = el('button', null, '★ Alle als Stammartikel');
      all.type = 'button';
      all.onclick = () => this._run(async () => {
        for (const item of d.items.filter(x => !this._favIds.has(x.id))) {
          const r = await this._call('set_favorite', {product_id: item.id, favorite: true,
            name: item.name, unit: item.unit || null, image_id: item.image_id || null});
          this._setFavorites(r.favorite_ids);
        }
        this._msg.textContent = 'Alle Artikel sind als Stammartikel gemerkt.';
      });
      nodes.push(all, ...d.items.map(item => {
        const row = this._row(item, item.unit);
        row.append(el('div', 'qty', `${item.quantity}×`), el('div', 'price', euro(item.price)), this._star(item));
        return row;
      }));
    }
    if (!nodes.length) nodes.push(el('div', 'sub', 'Keine Lieferung gefunden.'));
    this._order.replaceChildren(...nodes);
  }

  _search() {
    const query = this._input.value.trim();
    if (query.length < 2) return;
    this._input.blur();
    return this._run(async () => {
      const {results, count, query: term} = await this._call('search', {query});
      results.filter(r => r.favorite).forEach(r => this._favIds.add(r.id));
      this._close.hidden = false;
      this._results.replaceChildren(...results.map(r => {
        const row = this._row(r, r.unit);
        if (r.not_found) row.querySelector('.info').append(el('div', 'sub warn', 'Gerade nicht in den Suchtreffern'));
        const add = el('button', null, count > 1 ? `+${count}` : '+');
        add.setAttribute('aria-label', `${r.name} ${count} mal hinzufügen`);
        add.onclick = () => this._change('add_product', r.id, count);
        row.append(el('div', 'price', euro(r.price)), this._star(r, term), add);
        return row;
      }));
      if (!results.length) this._msg.textContent = 'Keine Treffer.';
      else this._msg.textContent = count > 1 ? `Menge erkannt: ${count} × ${term}` : '';
    });
  }

  _clearSearch() {
    this._results.replaceChildren();
    this._input.value = '';
    this._close.hidden = true;
    this._msg.textContent = '';
  }

  _row(item, sub) {
    const row = el('div', 'row');
    let pic = el('div', 'noimg');
    if (item.image_id && /^[A-Za-z0-9]+$/.test(item.image_id)) {
      pic = el('img');
      pic.loading = 'lazy';
      pic.alt = '';
      pic.referrerPolicy = 'no-referrer';
      // Deutschen Bildserver zuerst, für andere Länder der Reihe nach weiter.
      const hosts = ['de', 'nl', 'fr'];
      const next = () => {
        const host = hosts.shift();
        if (!host) return pic.replaceWith(el('div', 'noimg'));
        pic.src = `https://storefront-prod.${host}.picnicinternational.com/static/images/${item.image_id}/small.png`;
      };
      pic.onerror = next;
      next();
    }
    const info = el('div', 'info');
    info.append(el('div', 'name', item.name), el('div', 'sub', sub || ''));
    row.append(pic, info);
    return row;
  }

  _showCart(cart) {
    this._setFavorites(cart.favorite_ids);
    this._total.textContent = euro(cart.total);
    const time = new Date(cart.fetched_at * 1000).toLocaleTimeString('de-DE', {hour: '2-digit', minute: '2-digit'});
    this._sub.textContent = `${cart.count ?? cart.items.length} Artikel · Stand ${time}`;
    this._list.replaceChildren(...cart.items.map(item => {
      const row = this._row(item, item.unit);
      if (item.unavailable) row.querySelector('.info').append(el('div', 'sub warn', 'Nicht verfügbar'));
      const button = (text, label, fn) => {
        const b = el('button', null, text);
        b.setAttribute('aria-label', `${item.name}: ${label}`);
        b.onclick = fn;
        return b;
      };
      const plus = button('+', 'mehr', () => this._change('add_product', item.id, 1));
      if (item.max && item.quantity >= item.max) plus.dataset.locked = '1';
      row.append(el('div', 'price', euro(item.price)), this._star(item),
        button('−', 'weniger', () => this._change('remove_product', item.id, 1)),
        el('div', 'qty', item.quantity), plus,
        button('🗑', 'löschen', () => this._confirmDelete(item)));
      return row;
    }));
    if (!cart.items.length) this._list.append(el('div', 'sub', 'Der Warenkorb ist leer.'));
  }

  _confirmDelete(item) {
    // Zweimal tippen zum Löschen (keine Browser-Dialoge im Kiosk).
    const now = Date.now();
    if (this._pending && this._pending.id === item.id && now - this._pending.at < 4000) {
      this._pending = null;
      return this._change('remove_product', item.id, Math.min(item.quantity, 50));
    }
    this._pending = {id: item.id, at: now};
    this._msg.textContent = `Zum Löschen von „${item.name}“ nochmal auf 🗑 tippen.`;
  }
}
customElements.define('ipad-picnic-card', IpadPicnicCard);
window.customCards = window.customCards || [];
window.customCards.push({type: 'ipad-picnic-card', name: 'iPad Picnic Warenkorb'});
