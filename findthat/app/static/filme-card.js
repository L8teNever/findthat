// FindThat – Filme-Seite als Karte für das Dashboard „Filme“ in der Seitenleiste.
// Wird vom Add-on automatisch nach /config/www/findthat/ geschrieben; __INGRESS__ setzt das Add-on ein.
const FT_INGRESS = "__INGRESS__";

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
    this._started = false;
    this.shadowRoot.querySelector("iframe")?.remove();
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
    this.shadowRoot.appendChild(f);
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
