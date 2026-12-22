// FindThat – Filme-Seite als Karte für das Dashboard „Filme“ in der Seitenleiste.
// Wird vom Add-on automatisch nach /config/www/findthat/ geschrieben; __INGRESS__ setzt das Add-on ein.
const FT_INGRESS = "__INGRESS__";
// Knöpfe im Kopf von Home Assistant (Material Design Icons wie in HA)
const FT_ICONS = {
  search: "M9.5,3A6.5,6.5 0 0,1 16,9.5C16,11.11 15.41,12.59 14.44,13.73L14.71,14H15.5L20.5,19L19,20.5L14,15.5V14.71L13.73,14.44C12.59,15.41 11.11,16 9.5,16A6.5,6.5 0 0,1 3,9.5A6.5,6.5 0 0,1 9.5,3M9.5,5C7,5 5,7 5,9.5C5,12 7,14 9.5,14C12,14 14,12 14,9.5C14,7 12,5 9.5,5Z",
  filter: "M15,19.88C15.04,20.18 14.94,20.5 14.71,20.71C14.32,21.1 13.69,21.1 13.3,20.71L9.29,16.7C9.06,16.47 8.96,16.16 9,15.87V10.75L4.21,4.62C3.87,4.19 3.95,3.56 4.38,3.22C4.57,3.08 4.78,3 5,3V3H19V3C19.22,3 19.43,3.08 19.62,3.22C20.05,3.56 20.13,4.19 19.79,4.62L15,10.75V19.88M7.04,5L11,10.06V15.58L13,17.58V10.05L16.96,5H7.04Z",
  filterOn: "M14,12V19.88C14.04,20.18 13.94,20.5 13.71,20.71C13.32,21.1 12.69,21.1 12.3,20.71L10.29,18.7C10.06,18.47 9.96,18.16 10,17.87V12H9.97L4.21,4.62C3.87,4.19 3.95,3.56 4.38,3.22C4.57,3.08 4.78,3 5,3V3H19V3C19.22,3 19.43,3.08 19.62,3.22C20.05,3.56 20.13,4.19 19.79,4.62L14.03,12H14Z",
};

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
    this._btns?.forEach((b) => b.remove());
    this._btns = null;
    this._started = false;
    this.shadowRoot.querySelector("iframe")?.remove();
  }
  // Leiste oben rechts im Dashboard (hui-root → .action-items) finden
  _actionItems() {
    let n = this;
    while (n && n.localName !== "hui-root") n = n.parentNode instanceof ShadowRoot ? n.parentNode.host : n.parentNode || n.host;
    return n?.shadowRoot?.querySelector(".toolbar .action-items") || null;
  }
  // Suchen + Filter in den HA-Kopf; HA zeichnet die Leiste z. B. beim Bearbeiten neu, darum regelmäßig prüfen
  _bar() {
    const ai = this._actionItems();
    if (!ai) return;
    if (!this._btns) {
      const mk = (cmd, label, path) => {
        const b = document.createElement("ha-icon-button");
        b.classList.add("findthat-btn");
        b.label = label;
        b.path = path;
        b.title = label;
        b.addEventListener("click", () => this._cmd(cmd));
        return b;
      };
      this._btns = [mk("search", "Suchen", FT_ICONS.search), mk("filter", "Filtern", FT_ICONS.filter)];
      this._paint();
    }
    if (this._btns[0].parentNode !== ai) ai.prepend(...this._btns);
    this._hello();
  }
  _paint() {
    if (!this._btns) return;
    const n = this._state?.filter || 0;
    this._btns[1].path = n ? FT_ICONS.filterOn : FT_ICONS.filter;
    this._btns[1].label = this._btns[1].title = n ? `Filtern (${n} aktiv)` : "Filtern";
  }
  // Der Seite sagen, dass HA den Kopf übernimmt (dann blendet sie ihren eigenen aus)
  _hello() {
    const w = this.shadowRoot.querySelector("iframe")?.contentWindow;
    if (w && this._btns) w.postMessage({ type: "findthat/hello" }, "*");
  }
  _cmd(cmd) {
    const w = this.shadowRoot.querySelector("iframe")?.contentWindow;
    if (!w) return;
    // Gleiche Adresse: direkt aufrufen, damit am Handy die Tastatur aufgeht (Fokus braucht den Tipp)
    try { if (w.findthatCmd) return w.findthatCmd(cmd); } catch (e) { /* anderes Origin */ }
    w.postMessage({ type: "findthat/cmd", cmd }, "*");
  }
  async _session() {
    const r = await this._hass.callWS({ type: "supervisor/api", endpoint: "/ingress/session", method: "post" });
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
      if (msg) msg.textContent = "FindThat ist nicht erreichbar (nur für Administratoren oder Add-on gestoppt).";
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
        await this._hass.callWS({ type: "supervisor/api", endpoint: "/ingress/validate_session",
                                  method: "post", data: { session } });
      } catch (e) {
        try { session = await this._session(); } catch (e2) { /* nächster Versuch */ }
      }
    }, 60000);
  }
}
if (!customElements.get("findthat-filme-card")) customElements.define("findthat-filme-card", FindThatFilmeCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: "findthat-filme-card", name: "FindThat Filme", description: "Filme, Serien und Anime suchen, merken und als gesehen markieren." });
