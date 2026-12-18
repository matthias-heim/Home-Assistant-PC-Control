/**
 * PC Control card. Served and loaded by the pc_control integration, so there is nothing
 * to add to the dashboard resources.
 */
const PLATFORM = "pc_control";
const CONFIRM_TIMEOUT_MS = 4000;

const STATUS_COLORS = {
  on: "var(--success-color, #43a047)",
  app_offline: "var(--warning-color, #ffa600)",
  unresponsive: "var(--warning-color, #ffa600)",
  starting: "var(--info-color, #039be5)",
  stopping: "var(--info-color, #039be5)",
  restarting: "var(--info-color, #039be5)",
  off: "var(--secondary-text-color, #727272)",
};
const BUSY_STATES = ["starting", "stopping", "restarting"];
const HINTS = {
  app_offline:
    "The PC is on, but the PC Control app does not answer. It starts once you sign in to Windows.",
  unresponsive:
    "The PC draws power, but is not reachable on the network. It might be starting up.",
};

// The keys are the translation keys of the entities of the integration.
const BUTTONS = {
  start: { icon: "mdi:power", label: "Start", states: ["off", "unresponsive"] },
  shutdown: { icon: "mdi:power", label: "Shut down", states: ["on"], confirm: true },
  hibernate: { icon: "mdi:power-sleep", label: "Hibernate", states: ["on"], confirm: true },
  sleep: { icon: "mdi:weather-night", label: "Sleep", states: ["on"], confirm: true },
  restart: { icon: "mdi:restart", label: "Restart", states: ["on"], confirm: true },
};

const STYLE = `
  :host { display: block; }
  ha-card { height: 100%; box-sizing: border-box; padding: 16px; display: flex;
    flex-direction: column; gap: 14px; justify-content: center; }
  button { font: inherit; color: inherit; background: none; border: 0; margin: 0;
    padding: 0; cursor: pointer; -webkit-tap-highlight-color: transparent; }
  button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  [hidden] { display: none !important; }

  .header { display: flex; align-items: center; gap: 12px; text-align: start;
    border-radius: 12px; min-width: 0; }
  .badge { position: relative; flex: none; width: 44px; height: 44px; border-radius: 50%;
    display: grid; place-items: center; color: var(--status-color); }
  .badge::before { content: ""; position: absolute; inset: 0; border-radius: 50%;
    background: var(--status-color); opacity: 0.18; }
  .busy .badge::after { content: ""; position: absolute; inset: -2px; border-radius: 50%;
    border: 2px solid transparent; border-top-color: var(--status-color);
    animation: spin 1s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  @media (prefers-reduced-motion: reduce) { .busy .badge::after { animation-duration: 4s; } }
  .text { min-width: 0; }
  .name, .status { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .name { font-weight: 500; font-size: 1.05em; color: var(--primary-text-color); }
  .status { font-size: 0.9em; color: var(--secondary-text-color); }

  .signals { display: flex; flex-wrap: wrap; gap: 8px; }
  .signal { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px;
    border-radius: 999px; font-size: 0.85em; color: var(--primary-text-color);
    background: rgba(127, 127, 127, 0.14); }
  .signal ha-icon { --mdc-icon-size: 16px; color: var(--signal-color); }

  .hint { margin: 0; font-size: 0.85em; line-height: 1.4;
    color: var(--secondary-text-color); }

  .actions { display: flex; flex-wrap: wrap; gap: 8px; }
  .action { flex: 1 1 130px; display: flex; align-items: center; justify-content: center; gap: 8px;
    min-height: 42px; padding: 0 10px; border-radius: 12px; font-size: 0.92em;
    color: var(--primary-text-color); background: rgba(127, 127, 127, 0.14);
    transition: background-color 0.15s; }
  .action:hover { background: rgba(127, 127, 127, 0.24); }
  .action ha-icon { --mdc-icon-size: 20px; flex: none; }
  .action.start { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .action.start:hover { filter: brightness(1.08); }
  .action:disabled { opacity: 0.5; cursor: progress; }
  .action.confirm { background: var(--error-color, #db4437); color: #fff; }
`;

const element = (tag, className, ...children) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children);
  return node;
};

const icon = (name) => {
  const node = document.createElement("ha-icon");
  node.icon = name;
  return node;
};

/** Map the entities of the same PC by translation key. */
const findEntities = (hass, statusEntity) => {
  const deviceId = hass.entities[statusEntity]?.device_id;
  const found = {};
  if (!deviceId) return found;
  for (const entry of Object.values(hass.entities)) {
    if (entry.device_id === deviceId && entry.platform === PLATFORM) {
      found[entry.translation_key] = entry.entity_id;
    }
  }
  return found;
};

const isStatusEntity = (hass, entityId) => {
  const entry = hass.entities[entityId];
  return entry?.platform === PLATFORM && entry.translation_key === "status";
};

class PcControlCard extends HTMLElement {
  static getStubConfig(hass) {
    return {
      entity: Object.keys(hass.entities).find((id) => isStatusEntity(hass, id)) ?? "",
    };
  }

  static getConfigForm() {
    const labels = {
      entity: "PC (status sensor)",
      name: "Name",
      show_signals: "Show ping, app and power draw",
      confirm: "Ask before stopping or restarting the PC",
    };
    return {
      schema: [
        {
          name: "entity",
          required: true,
          selector: {
            entity: {
              filter: { integration: PLATFORM, domain: "sensor", device_class: "enum" },
            },
          },
        },
        { name: "name", selector: { text: {} } },
        { name: "show_signals", default: true, selector: { boolean: {} } },
        { name: "confirm", default: true, selector: { boolean: {} } },
      ],
      computeLabel: (schema) => labels[schema.name],
    };
  }

  setConfig(config) {
    if (!config.entity) throw new Error("Select the status sensor of a PC");
    this._config = { show_signals: true, confirm: true, ...config };
    this._update();
  }

  set hass(hass) {
    const previous = this._hass;
    this._hass = hass;
    // hass changes with every entity in the home. Skip the ones this card does not show.
    if (
      !previous ||
      previous.entities !== hass.entities ||
      previous.locale !== hass.locale ||
      this._shown?.some((id) => previous.states[id] !== hass.states[id])
    ) {
      this._update();
    }
  }

  getCardSize() {
    return 3;
  }

  getGridOptions() {
    return { columns: 12, rows: "auto", min_columns: 6 };
  }

  disconnectedCallback() {
    this._resetConfirm();
  }

  _build() {
    const root = this.attachShadow({ mode: "open" });
    const style = document.createElement("style");
    style.textContent = STYLE;
    this._card = document.createElement("ha-card");

    this._name = element("div", "name");
    this._status = element("div", "status");
    this._status.setAttribute("role", "status");
    this._header = element(
      "button",
      "header",
      element("span", "badge", icon("mdi:desktop-tower-monitor")),
      element("span", "text", this._name, this._status),
    );
    this._header.type = "button";
    this._header.addEventListener("click", () => this._moreInfo(this._config.entity));
    this._signals = element("div", "signals");
    this._hint = element("p", "hint");
    this._actions = element("div", "actions");
    this._card.append(this._header, this._signals, this._hint, this._actions);
    root.append(style, this._card);
  }

  _update() {
    if (!this._hass || !this._config) return;
    if (!this.shadowRoot) this._build();

    const { entity } = this._config;
    const hass = this._hass;
    const stateObj = hass.states[entity];
    const entities = findEntities(hass, entity);
    const powerEntity = stateObj?.attributes.power_entity;
    this._shown = [entity, powerEntity, ...Object.values(entities)].filter(Boolean);

    const state = stateObj?.state;
    const deviceName = hass.devices?.[hass.entities[entity]?.device_id];
    this._name.textContent =
      this._config.name || deviceName?.name_by_user || deviceName?.name || "PC";
    this._status.textContent = stateObj
      ? hass.formatEntityState(stateObj)
      : `${entity} was not found`;
    this._card.style.setProperty("--status-color", STATUS_COLORS[state] ?? STATUS_COLORS.off);
    this._card.classList.toggle("busy", BUSY_STATES.includes(state));

    this._hint.textContent = HINTS[state] ?? "";
    this._hint.hidden = !HINTS[state];
    this._updateSignals(entities, powerEntity);
    this._updateActions(entities, state);
  }

  _updateSignals(entities, powerEntity) {
    const signals = [];
    if (this._config.show_signals) {
      for (const [key, name, label] of [
        ["ping", "mdi:lan-connect", "Ping"],
        ["app", "mdi:application-cog", "App"],
      ]) {
        const stateObj = this._hass.states[entities[key]];
        if (!stateObj) continue;
        const on = stateObj.state === "on";
        signals.push({
          entityId: entities[key],
          icon: name,
          text: label,
          description: `${label}: ${this._hass.formatEntityState(stateObj)}`,
          color: on ? STATUS_COLORS.on : STATUS_COLORS.off,
        });
      }
      const power = this._hass.states[powerEntity];
      if (power) {
        const text = this._hass.formatEntityState(power);
        signals.push({
          entityId: powerEntity,
          icon: "mdi:flash",
          text,
          description: `Power draw: ${text}`,
          color: "var(--secondary-text-color)",
        });
      }
    }
    this._signals.hidden = signals.length === 0;
    this._signals.replaceChildren(
      ...signals.map((signal) => {
        const chip = element("button", "signal", icon(signal.icon), signal.text);
        chip.type = "button";
        chip.title = signal.description;
        chip.setAttribute("aria-label", signal.description);
        chip.style.setProperty("--signal-color", signal.color);
        chip.addEventListener("click", () => this._moreInfo(signal.entityId));
        return chip;
      }),
    );
  }

  _updateActions(entities, state) {
    const visible = Object.entries(BUTTONS).filter(([key, button]) => {
      const stateObj = this._hass.states[entities[key]];
      return (
        stateObj && stateObj.state !== "unavailable" && button.states.includes(state)
      );
    });
    this._actions.hidden = visible.length === 0;

    // Keep the elements while the same actions are offered, so focus is not lost.
    const signature = visible.map(([key]) => `${key}:${entities[key]}`).join();
    if (signature === this._actionSignature) return;
    this._actionSignature = signature;
    this._resetConfirm();
    this._actions.replaceChildren(
      ...visible.map(([key, button]) => {
        const label = element("span", "", button.label);
        const node = element("button", `action ${key}`, icon(button.icon), label);
        node.type = "button";
        node.addEventListener("click", () =>
          this._handleAction(node, label, button, entities[key]),
        );
        return node;
      }),
    );
  }

  _handleAction(node, label, button, entityId) {
    const confirmed = this._confirm?.node === node;
    this._resetConfirm();
    if (button.confirm && this._config.confirm && !confirmed) {
      node.classList.add("confirm");
      label.textContent = "Confirm?";
      const timeout = setTimeout(() => this._resetConfirm(), CONFIRM_TIMEOUT_MS);
      this._confirm = { node, label, text: button.label, timeout };
      return;
    }
    // Takes a moment, because the PC is contacted first.
    node.disabled = true;
    this._hass
      .callService("button", "press", { entity_id: entityId })
      .catch(() => {}) // The frontend already shows the message.
      .finally(() => {
        node.disabled = false;
      });
  }

  _resetConfirm() {
    if (!this._confirm) return;
    clearTimeout(this._confirm.timeout);
    this._confirm.node.classList.remove("confirm");
    this._confirm.label.textContent = this._confirm.text;
    this._confirm = undefined;
  }

  _moreInfo(entityId) {
    this.dispatchEvent(
      new CustomEvent("hass-more-info", {
        bubbles: true,
        composed: true,
        detail: { entityId },
      }),
    );
  }
}

if (!customElements.get("pc-control-card")) {
  customElements.define("pc-control-card", PcControlCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "pc-control-card",
    name: "PC Control",
    description: "Shows the state of a PC, and starts or stops it.",
    documentationURL: "https://github.com/matthias-heim/Home-Assistant-PC-Control#dashboard-card",
    preview: true,
    getEntitySuggestion: (hass, entityId) =>
      isStatusEntity(hass, entityId)
        ? { config: { type: "custom:pc-control-card", entity: entityId } }
        : null,
  });
}
