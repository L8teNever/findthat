// FindThat – Filme-Seite als Karte für das Dashboard „Filme“ in der Seitenleiste.
// Wird vom Add-on automatisch nach /config/www/findthat/ geschrieben; __INGRESS__ setzt das Add-on ein.
const FT_INGRESS = "__INGRESS__";
const FT_SLUG = "__SLUG__";
// Knöpfe im Kopf von Home Assistant (Material Design Icons wie in HA)
const FT_ICONS = {
  search: "M9.5,3A6.5,6.5 0 0,1 16,9.5C16,11.11 15.41,12.59 14.44,13.73L14.71,14H15.5L20.5,19L19,20.5L14,15.5V14.71L13.73,14.44C12.59,15.41 11.11,16 9.5,16A6.5,6.5 0 0,1 3,9.5A6.5,6.5 0 0,1 9.5,3M9.5,5C7,5 5,7 5,9.5C5,12 7,14 9.5,14C12,14 14,12 14,9.5C14,7 12,5 9.5,5Z",
  filter: "M15,19.88C15.04,20.18 14.94,20.5 14.71,20.71C14.32,21.1 13.69,21.1 13.3,20.71L9.29,16.7C9.06,16.47 8.96,16.16 9,15.87V10.75L4.21,4.62C3.87,4.19 3.95,3.56 4.38,3.22C4.57,3.08 4.78,3 5,3V3H19V3C19.22,3 19.43,3.08 19.62,3.22C20.05,3.56 20.13,4.19 19.79,4.62L15,10.75V19.88M7.04,5L11,10.06V15.58L13,17.58V10.05L16.96,5H7.04Z",
  filterOn: "M14,12V19.88C14.04,20.18 13.94,20.5 13.71,20.71C13.32,21.1 12.69,21.1 12.3,20.71L10.29,18.7C10.06,18.47 9.96,18.16 10,17.87V12H9.97L4.21,4.62C3.87,4.19 3.95,3.56 4.38,3.22C4.57,3.08 4.78,3 5,3V3H19V3C19.22,3 19.43,3.08 19.62,3.22C20.05,3.56 20.13,4.19 19.79,4.62L14.03,12H14Z",
  back: "M20,11V13H8L13.5,18.5L12.08,19.92L4.16,12L12.08,4.08L13.5,5.5L8,11H20Z",
  close: "M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z",
  dReload: "M17.65,6.35C16.2,4.9 14.21,4 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20C15.73,20 18.84,17.45 19.73,14H17.65C16.83,16.33 14.61,18 12,18A6,6 0 0,1 6,12A6,6 0 0,1 12,6C13.66,6 15.14,6.69 16.22,7.78L13,11H20V4L17.65,6.35Z",
  dMore: "M11,9H13V7H11M12,20C7.59,20 4,16.41 4,12C4,7.59 7.59,4 12,4C16.41,4 20,7.59 20,12C20,16.41 16.41,20 12,20M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2M11,17H13V11H11V17Z",
};
// Wird in den Shadow-DOM von hui-root gehängt: eigene Teile im HA-Kopf, die drei Punkte usw. weg
const FT_STYLE = `
  .toolbar.ft .action-items > :not(.ft-el) { display: none !important; }
  .toolbar.ft:not(.ft-detail):not(.ft-search) > .ft-back,
  .toolbar.ft:not(.ft-detail) > .ft-title,
  .toolbar.ft:not(.ft-search) > .ft-search,
  .toolbar.ft:not(.ft-detail) .ft-act,
  .toolbar.ft.ft-detail .ft-main,
  .toolbar.ft.ft-search .ft-btn-search { display: none !important; }
  .toolbar.ft.ft-detail > :not(.ft-el):not(.action-items),
  .toolbar.ft.ft-search > :not(.ft-el):not(.action-items) { display: none !important; }
  .toolbar.ft > .ft-title { flex: 1; min-width: 0; margin-inline-start: 8px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .toolbar.ft > .ft-search { flex: 1; min-width: 0; display: flex; align-items: center; height: 40px; margin: 0 4px 0 6px;
    padding: 0 4px 0 14px; border-radius: 20px; background: color-mix(in srgb, var(--app-header-text-color, #fff) 14%, transparent); }
  .ft-search input { flex: 1; min-width: 0; border: 0; outline: 0; background: none; color: inherit; font: inherit; font-size: 16px; }
  .ft-search input::placeholder { color: inherit; opacity: .7; }
  .ft-search input::-webkit-search-cancel-button { display: none; }
  .ft-search ha-icon-button { --mdc-icon-button-size: 36px; --mdc-icon-size: 20px; }
  .ft-search.empty ha-icon-button { visibility: hidden; }
`;

class FindThatFilmeCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" }).innerHTML = `<style>
        :host { display: block; height: calc(100vh - var(--header-height, 56px) - env(safe-area-inset-top, 0px) - env(safe-area-inset-bottom, 0px)); }
        iframe { border: 0; width: 100%; height: 100%; display: block; background: var(--primary-background-color); }
        .msg { padding: 24px; color: var(--secondary-text-color); font-family: var(--paper-font-body1_-_font-family, sans-serif); }
      </style><div class="msg">Lädt …</div>`;
  }
  setConfig(config) { this._config = config; }
  getCardSize() { return 12; }
  set hass(hass) {
    this._hass = hass;
    if (!this._started && this.isConnected) this._start();
  }
  connectedCallback() { if (this._hass && !this._started) this._start(); }
  disconnectedCallback() {
    clearInterval(this._timer);
    clearInterval(this._barTimer);
    window.removeEventListener("message", this._onMsg);
    this._els?.forEach((b) => b.remove());
    this._els = null;
    this._acts = {};
    this._tb?.classList.remove("ft", "ft-detail", "ft-search");
    this._styleEl?.remove();
    this._started = false;
    this.shadowRoot.querySelector("iframe")?.remove();
  }
  _root() {
    let n = this;
    while (n && n.localName !== "hui-root") n = n.parentNode instanceof ShadowRoot ? n.parentNode.host : n.parentNode || n.host;
    return n?.shadowRoot || null;
  }
  _btn(cls, label, path, onClick) {
    const b = document.createElement("ha-icon-button");
    b.classList.add("ft-el", ...cls.split(" ").filter(Boolean));
    b.label = b.title = label;
    b.path = path;
    b.addEventListener("click", onClick);
    return b;
  }
  // Eigene Teile in den HA-Kopf; HA zeichnet ihn z. B. beim Bearbeiten neu, darum jede Sekunde prüfen
  _bar() {
    const root = this._root();
    const tb = root?.querySelector(".toolbar");
    const ai = tb?.querySelector(".action-items");
    if (!ai) return;
    if (!this._styleEl) {
      this._styleEl = document.createElement("style");
      this._styleEl.textContent = FT_STYLE;
    }
    if (this._styleEl.parentNode !== root) root.appendChild(this._styleEl);
    if (!this._els) {
      this._acts = {};
      const back = this._btn("ft-back", "Zurück", FT_ICONS.back, () => this._back());
      const title = document.createElement("div");
      title.className = "ft-el ft-title main-title";
      const box = document.createElement("div");
      box.className = "ft-el ft-search empty";
      const inp = document.createElement("input");
      inp.type = "search";
      inp.placeholder = "Film, Serie oder Anime suchen …";
      inp.autocomplete = "off";
      inp.enterKeyHint = "search";
      const clr = this._btn("", "Leeren", FT_ICONS.close, () => { inp.value = ""; this._query(""); inp.focus(); });
      inp.addEventListener("input", () => this._query(inp.value));
      inp.addEventListener("keydown", (e) => {
        if (e.key === "Escape") this._search(false);
        if (e.key === "Enter") inp.blur();  // Tastatur weg, Treffer sehen
      });
      box.append(inp, clr);
      const search = this._btn("ft-main ft-btn-search", "Suchen", FT_ICONS.search, () => this._search(true));
      const filter = this._btn("ft-main", "Filtern", FT_ICONS.filter, () => this._cmd("filter"));
      this._els = [back, title, box, search, filter];
      Object.assign(this, { _backEl: back, _titleEl: title, _boxEl: box, _inp: inp, _filterEl: filter });
      this._paint();
    }
    if (this._tb !== tb) { this._tb = tb; this._paint(); }
    tb.classList.add("ft");
    if (this._backEl.parentNode !== tb) tb.prepend(this._backEl, this._titleEl);
    if (this._boxEl.parentNode !== tb) ai.before(this._boxEl);
    if (this._els[3].parentNode !== ai) ai.prepend(this._els[3], this._els[4]);
    this._hello();
  }
  _search(on) {
    this._searching = on;
    if (!on && this._inp.value) { this._inp.value = ""; this._query(""); }
    this._cmd({ search: on });
    this._paint();
    if (on) this._inp.focus();
  }
  _query(q) {
    this._boxEl.classList.toggle("empty", !q);
    this._cmd({ q });
  }
  _back() {
    if (this._state?.detail) this._cmd("back");
    else this._search(false);
  }
  _paint() {
    if (!this._els) return;
    const st = this._state || {}, n = st.filter || 0, d = st.detail;
    this._filterEl.path = n ? FT_ICONS.filterOn : FT_ICONS.filter;
    this._filterEl.label = this._filterEl.title = n ? `Filtern (${n} aktiv)` : "Filtern";
    const tb = this._tb;
    tb?.classList.toggle("ft-detail", !!d);
    tb?.classList.toggle("ft-search", !d && !!this._searching);
    this._titleEl.textContent = d?.title || "";
    // Knöpfe der Detailseite (Neu laden, Mehr Infos) wandern in den HA-Kopf
    const want = new Set((d?.actions || []).map((a) => a.id));
    for (const [id, b] of Object.entries(this._acts)) if (!want.has(id)) { b.remove(); delete this._acts[id]; }
    const ai = tb?.querySelector(".action-items");
    for (const a of d?.actions || []) {
      if (!this._acts[a.id]) {
        this._acts[a.id] = this._btn("ft-act", a.label, FT_ICONS[a.id] || FT_ICONS.dMore, () => this._cmd({ action: a.id }));
        this._els.push(this._acts[a.id]);
      }
      if (ai && this._acts[a.id].parentNode !== ai) ai.append(this._acts[a.id]);
    }
  }
  // Der Seite sagen, dass HA den Kopf übernimmt (dann blendet sie ihren eigenen aus)
  _hello() {
    const w = this.shadowRoot.querySelector("iframe")?.contentWindow;
    if (w && this._els) w.postMessage({ type: "findthat/hello" }, "*");
  }
  _cmd(cmd) {
    const w = this.shadowRoot.querySelector("iframe")?.contentWindow;
    if (!w) return;
    try { if (w.findthatCmd) return w.findthatCmd(cmd); } catch (e) { /* anderes Origin */ }
    w.postMessage({ type: "findthat/cmd", cmd }, "*");
  }
  async _session() {
    // supervisor/ingress/session dürfen auch Nicht-Admins nutzen (Add-on hat panel_admin: false);
    // ältere HA-Versionen kennen den Befehl nicht, dann der alte Weg (nur Admins)
    let r;
    try {
      r = await this._hass.callWS({ type: "supervisor/ingress/session", slug: FT_SLUG });
    } catch (e) {
      r = await this._hass.callWS({ type: "supervisor/api", endpoint: "/ingress/session", method: "post" });
    }
    const secure = location.protocol === "https:" ? ";Secure" : "";
    document.cookie = `ingress_session=${r.session};path=/api/hassio_ingress/;SameSite=Strict${secure}`;
    return r.session;
  }
  async _start() {
    this._started = true;
    const msg = this.shadowRoot.querySelector(".msg");
    let session;
    try {
      session = await this._session();
    } catch (e) {
      if (msg) msg.textContent = "FindThat ist gerade nicht erreichbar (Add-on gestoppt?).";
      this._started = false;
      return;
    }
    if (!this._started) return;
    msg?.remove();
    const f = document.createElement("iframe");
    f.title = "Filme";
    f.allow = "clipboard-write";
    f.src = `${FT_INGRESS}/?view=filme`;
    f.addEventListener("load", () => this._hello());
    this.shadowRoot.appendChild(f);
    this._onMsg = (ev) => {
      if (ev.source !== f.contentWindow || ev.data?.type !== "findthat/state") return;
      this._state = ev.data;
      this._paint();
    };
    window.addEventListener("message", this._onMsg);
    this._bar();
    this._barTimer = setInterval(() => this._bar(), 1000);
    // Sitzung frisch halten wie die normale Add-on-Seite
    this._timer = setInterval(async () => {
      try {
        await this._hass.callWS({ type: "supervisor/ingress/validate_session", session });
      } catch (e) {
        try { session = await this._session(); } catch (e2) { /* nächster Versuch */ }
      }
    }, 60000);
  }
}
if (!customElements.get("findthat-filme-card")) customElements.define("findthat-filme-card", FindThatFilmeCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: "findthat-filme-card", name: "FindThat Filme", description: "Filme, Serien und Anime suchen, merken und als gesehen markieren." });
