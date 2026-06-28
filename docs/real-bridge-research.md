# Real Philips Hue Bridge (BSB002) — Observable API Behaviour

Reference notes on how the **real** Hue Bridge v2 (model BSB002) behaves on its public
interfaces, gathered to improve diyHue's fidelity. Sources:

- The official Hue API v1 + CLIP v2 specifications and the community OpenAPI spec.
- Behaviour observed on the wire (HTTP/SSE responses, DTLS stream, light commands).
- Published integrator reports (rate limits).

Every external claim is linked to its source. Items resting only on community observation (no
open official source) are flagged **[RE]**.

---

## 1. Hue API & command processing (fidelity reference for diyHue)

> Official v2 docs (`developers.meethue.com/develop/hue-api-v2/`) are login-gated. The authoritative
> machine-readable substitute is the community [openhue-api](https://github.com/openhue/openhue-api)
> OpenAPI spec, whose field names/enums match the official reference verbatim.

### 1.1 v1 (legacy) REST API

- Base: `https://<bridge-ip>/api/<username>/…`. Create a username via
  `POST /api {"devicetype":"app#device"}` → first call returns error **101** (link button not
  pressed) → press button → `{"success":{"username":"<32-hex>"}}`.
- `GET /api/<username>` returns the whole datastore: `lights`, `groups`, `config`, `schedules`,
  `scenes`, `rules`, `sensors`, `resourcelinks`, keyed by stringified integer IDs.
- **Light state** (`PUT /lights/<id>/state`): `on`, `bri` 1–254 (**0 ≠ off**), `hue` 0–65535,
  `sat` 0–254, `ct` 153–500 (mired), `xy` `[0..1,0..1]`, `alert` (`none`/`select`/`lselect`),
  `effect` (`none`/`colorloop`), `transitiontime` centiseconds (**default 4** = 400 ms), and the
  `bri_inc`/`sat_inc`/`hue_inc`/`ct_inc`/`xy_inc` relative variants. Read-only `colormode`
  (`hs`/`xy`/`ct`) and `reachable`.
- **Rules engine**: each rule = `conditions[]` + `actions[]`. Condition `{address, operator,
  value}`; operators `eq`, `gt`, `lt`, `dx` (changed — fires on change), `ddx` (delayed change),
  `stable`/`not stable`, `in`/`not in`. **Values are always strings.** `dx`/`ddx` are placed on
  `state/lastupdated` so a repeated identical value still triggers.

### 1.2 CLIP v2 API (`/clip/v2/resource`)

- Endpoints: `GET /clip/v2/resource[/<type>[/<id>]]`, `PUT`, `POST` (create), `DELETE`. Every call
  carries header **`hue-application-key: <key>`** (same value as the v1 username).
- ~36 resource `rtype` values incl. `device`, `bridge`, `bridge_home`, `room`, `zone`, `light`,
  `grouped_light`, `scene`, `smart_scene`, `button`, `relative_rotary`, `motion`, `temperature`,
  `light_level`, `entertainment`, `entertainment_configuration`, `zigbee_connectivity`,
  `behavior_script`, `behavior_instance`, `geofence_client`, `homekit`, `matter`, …
- Envelope: `{"errors":[…], "data":[…]}`. Every resource has `type`, `id` (UUID), `id_v1`
  (back-ref like `/lights/8`); most have `owner`. Cross-links use `ResourceIdentifier
  {rid, rtype}`.
- **Device/service composition**: one physical product = one `device` resource listing `services[]`
  (ResourceIdentifiers); each service resource carries `owner → device`. A color bulb's device →
  `light` + `zigbee_connectivity`; a motion sensor's device → `motion` + `temperature` +
  `light_level` + `device_power` + `zigbee_connectivity`.
- **`light` service**: `on.on`, `dimming.brightness` **0–100 float %** (note: not 1–254),
  `color_temperature.mirek` 153–500, `color.xy`+`gamut`, `dynamics`, `gradient`, `effects`/
  `effects_v2`/`timed_effects`, `signaling`, `powerup`, `mode` (`normal`/`streaming`).
- **`grouped_light`**: `on` = any member on; `dimming.brightness` = average of *on* members.

### 1.3 Event stream (SSE)

- `GET /eventstream/clip/v2` with `hue-application-key` + `Accept: text/event-stream`.
- Frames: `id: <unix-ts>:0` / `data: [ <Event>, … ]`. Each `Event` =
  `{id, type: add|update|delete|error, creationtime, data: [ <partial resources> ]}`; partials carry
  at least `id`, `type`, `owner`, `id_v1`, and the changed feature.
- One command can emit **batched** events including cascaded `grouped_light` rollups for the room,
  the zone, and `bridge_home` (group 0).
- Bridge keeps **no persistent buffer** (purges after a few minutes); ~one stream per app-key.

### 1.4 Command processing behaviour

- **Documented rate limits**: the bridge "is not able to consistently handle more than **10 'light'
  commands or 1 'group' command per second**." Integrators (Home Assistant, Homebridge) queue at
  exactly these limits. Overload → dropped/merged commands or HTTP **429**.
  ([HA #60745](https://github.com/home-assistant/core/issues/60745))
- Prefer addressing a `grouped_light`/group action over N individual light writes; coalesce
  per-light writes to ~10/s.
- Transition default **400 ms**. **[RE]** `reachable` is inferred from periodic Zigbee poll
  failures — not instantaneous; an emulator must synthesise it for its backends.

### 1.5 Entertainment / streaming

- Start/stop: `PUT entertainment_configuration/<id>` with `{"action":"start"|"stop"}`; targeted
  lights flip to `mode: streaming`.
- Transport: **DTLS 1.2, PSK-only, UDP port 2100**, cipher
  `TLS_PSK_WITH_AES_128_GCM_SHA256`. PSK **identity = app-key**, PSK **key = `clientkey`** (obtained
  by registering with `{"devicetype":"app#x","generateclientkey":true}`).
- **HueStream packet [RE]**: header ASCII `"HueStream"` + version (`0x01 0x00` v1 / `0x02 0x00` v2)
  + sequence byte + reserved + colour-space byte (`0x00` RGB / `0x01` xy+bri) + reserved. v2 body =
  36-byte entertainment_configuration UUID, then per channel `[channel_id(1), C1(2), C2(2), C3(2)]`.
- Client streams ~50 Hz; bridge forwards to Zigbee at ~25 Hz.

### 1.6 Auth summary

- App-key/username = `POST /api` + link button. Same value is the v2 `hue-application-key`.
- `clientkey` (16-byte PSK) only used for the DTLS Entertainment connection.
- Local v2 uses only the app-key header over a self-signed bridge TLS cert. The cloud Remote API
  (`api.meethue.com`) uses a separate OAuth2 + digest/token flow (not implemented by local
  emulators).

---

### Items resting only on community observation (no open official source)

HueStream byte layout; `reachable`/connectivity timing; internal debounce/coalescing beyond the
published rate limits; `relative_rotary` and `behavior_instance.configuration` payload schemas; SSE
single-connection/reconnect rules.

## Sources

- openhue-api (CLIP v2 OpenAPI spec): <https://github.com/openhue/openhue-api>
- Burgestrand Hue API (v1 reference): <https://www.burgestrand.se/hue-api/>
- iotech.blog — Hue Entertainment API: <https://iotech.blog/posts/philips-hue-entertainment-api/>
- Home Assistant rate-limit issue #60745: <https://github.com/home-assistant/core/issues/60745>
