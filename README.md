# Home Assistant — Legrand Radiant

A custom [Home Assistant](https://www.home-assistant.io/) integration for **Legrand Radiant
WiFi smart switches** via the Legrand cloud API (the same API the Legrand
Smart Lights / Ambient mobile app uses).

This is a Python port of the
[homebridge-legrand-radiant](https://github.com/aldrichang/homebridge-legrand-radiant)
plugin, adapted to Home Assistant.

> Not affiliated with or endorsed by Legrand. Uses a reverse-engineered cloud API. Use at your own risk.

## Features

- 🔌 `wifiSwitch` devices → Home Assistant **switch** entities
- 🔐 OAuth2 (Azure AD B2C, PKCE) login with email/password; refresh token persisted across restarts
- 🔄 Automatic device discovery
- 📡 Real-time state via the cloud `getState` command (polled every 30s)
- 🚦 Offline devices are marked *unavailable* rather than reported with stale state

## Requirements

- Home Assistant 2024.8.0 or newer
- A Legrand Smart Lights account **without 2FA** (2FA is not supported)

## Installation

### HACS (custom repository)

1. HACS → ⋮ → **Custom repositories**
2. Add this repository, category **Integration**
3. Install **Legrand Radiant**, then restart Home Assistant

### Manual

Copy `custom_components/legrand_radiant` into your Home Assistant `config/custom_components/`
directory and restart.

## Configuration

1. Settings → **Devices & Services** → **Add Integration**
2. Search for **Legrand Radiant**
3. Enter your Legrand Smart Lights **email** and **password**

Devices are discovered automatically and grouped under your home ("plant").

To change how often state is polled, open the integration's **Configure** dialog and set the
**polling interval** (seconds, minimum 10; default 30).

## How it works

```
Home Assistant → Legrand Cloud API → Your WiFi switch
```

1. **Auth** — Azure AD B2C OAuth2 + PKCE, impersonating the iOS app to obtain a bearer token.
2. **Discovery** — `GET /plants` then `/plants/{id}/modules`.
3. **State** — `POST /devicemanagement/api/v2.0/modules/{id}/commands/getState` per device.
   (The `status` field in the device list is cached and can be stale, so it is not used for state.)
4. **Control** — `POST .../commands/setState` with `{state, level?}`.

## Development & testing

A standalone script validates the API client against the live cloud, independent of Home Assistant:

```bash
python3 -m venv .venv && .venv/bin/pip install aiohttp
LEGRAND_EMAIL=you@example.com LEGRAND_PASSWORD=... .venv/bin/python scripts/test_api.py discover
LEGRAND_EMAIL=... LEGRAND_PASSWORD=... .venv/bin/python scripts/test_api.py status <device_id>
```

## Limitations & notes

- Relies on hardcoded app secrets (APIM subscription key, OAuth client id) and an HTML-scraped
  B2C login flow — both can break if Legrand changes them.
- No 2FA support.
- Cloud polling (no local control / push). Real-time push is a possible future improvement.

## License

MIT
