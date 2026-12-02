# Scan App — Exact Design Specification

Version 1.0 · Target: ERPNext / Frappe v15

---

## 1. Purpose

A single-screen installable web app (PWA) for shop-floor staff. It does exactly three things:

1. Read a Sales Order number (camera scan or typed).
2. Show a small, fixed set of facts about that order.
3. Offer **only** the workflow status buttons that this specific user is allowed to press, and apply them.

No lists, no search, no forms, no editing, no navigation. Everything else stays in the normal ERPNext desk.

## 2. Non-goals (explicitly out of scope for v1)

| Not doing | Why |
|---|---|
| Job Cards | Not used by the company |
| Creating Sales Orders | Out of scope |
| Editing any SO field | Prevents mistakes |
| Offline creation of orders | Not needed |
| Multi-doctype support | YAGNI — Sales Order only, extendable later |
| Push notifications | Not needed |
| Native app / Play Store | PWA is enough |

## 3. Actors

| Actor | Capability |
|---|---|
| Operator (shop floor) | Scan, view, press one allowed button |
| Supervisor | Same app + more workflow transitions (comes free from roles) |
| Admin | Uses the normal desk: configures workflow, roles, settings, reads audit log |

**There is no separate permission system.** The app asks Frappe "what can this user do to this document right now?" and renders the answer. If you change the Workflow in the desk tomorrow, the app changes with zero code.

---

## 4. Screen inventory

Six screens total. Only S1 and S2 are ever "navigated" to; S3–S6 are overlays/transient.

```
S1 SCAN  ──scan/type──▶  S2 ORDER  ──tap button──▶  S3 CONFIRM
   ▲                        │                            │
   │                        │ no allowed action          ▼
   │                        ▼                       S4 RESULT
   │                     S6 BLOCKED                      │
   └────────────────────────────────────────────────────┘
              (auto-return 3 s, or tap "Scan next")

  S5 QUEUE = bottom sheet, reachable from any screen when queue > 0
```

### S1 — SCAN (default screen, camera always on)

```
┌───────────────────────────────────┐
│  Scan Order            ● Online   │  header: title + status pill
├───────────────────────────────────┤
│ ┌───────────────────────────────┐ │
│ │                               │ │
│ │        [ camera feed ]        │ │  16:10, corner brackets,
│ │                               │ │  🔦 torch button if supported
│ │                               │ │
│ └───────────────────────────────┘ │
│   Point at the barcode on the     │  hint (from Settings)
│   order                           │
│                                   │
│  ───────────  or  ───────────     │
│                                   │
│ ┌───────────────────────────────┐ │
│ │  Type order number            │ │  input, 20 px font,
│ └───────────────────────────────┘ │  autocapitalize=characters
│ ┌───────────────────────────────┐ │
│ │          CONTINUE             │ │  64 px, full width
│ └───────────────────────────────┘ │
│                                   │
│  ⏳ 3 waiting to send             │  only when queue > 0
└───────────────────────────────────┘
```

**Behaviour**

- Camera starts on entry, stops when leaving S1 (saves battery).
- Detection loop: ~8 fps via `setTimeout(120ms)` + `BarcodeDetector`.
- Formats requested: `qr_code, code_128, code_39, ean_13, itf, codabar` (only those the device supports).
- Same code re-read within **2500 ms** is ignored (prevents the camera firing twice).
- On successful read: beep (WebAudio 880 Hz, 80 ms), haptic `navigator.vibrate(30)`, stop camera, go to lookup.
- Manual entry: `Enter` key or CONTINUE button. Input is trimmed, `\n\r\t` stripped, uppercased for the fallback attempt only.
- If camera is unavailable/denied/unsupported → camera area is replaced by a grey note, manual entry stays and is auto-focused. **The app must never be unusable because of the camera.**

### S2 — ORDER

```
┌───────────────────────────────────┐
│ ←            SO-00045       ● Online│
├───────────────────────────────────┤
│  ┌─────────────────────────────┐  │
│  │ Fabrication In Progress     │  │  workflow-state chip (amber)
│  └─────────────────────────────┘  │
│                                   │
│  Job name      Al Noor Tower P2   │
│  Cylinders     12                 │  info rows, 18 px, label grey
│  Customer      Al Noor Trading    │
│  Delivery      02-12-2026         │
│  PO No         PO-8891            │  (extra fields from Settings)
│                                   │
│  ⚠ Offline copy — last seen 10:32 │  only when offline
│                                   │
├───────────────────────────────────┤
│ ┌───────────────────────────────┐ │
│ │ ✅  FABRICATION COMPLETED     │ │  64 px, stacked,
│ └───────────────────────────────┘ │  one per allowed transition
└───────────────────────────────────┘
```

**Behaviour**

- Back arrow → S1, clears state, restarts camera.
- Buttons are generated **only** from the `transitions` array returned by the server. Never hardcoded, never cached across users.
- 0 transitions → the button area is replaced by a grey explanation box (see S6 logic, inline variant).
- The action buttons are disabled the instant one is tapped (`S.busy`), and stay disabled until S4 or an error.
- Info rows: only non-empty values are rendered. No empty rows.

### S3 — CONFIRM (modal)

```
┌───────────────────────────────────┐
│  Confirm                          │
│                                   │
│  Mark SO-00045 as                 │
│  "Fabrication Completed"?         │
│                                   │
│  ┌───────────┐ ┌───────────────┐  │
│  │  Cancel   │ │  YES, UPDATE  │  │
│  └───────────┘ └───────────────┘  │
└───────────────────────────────────┘
```

- Required for every action. No action ever applies on a single tap.
- If the order is already in the queue with a *different* pending transition, an extra line is added: `⚠ This order already has 1 change waiting to send.`
- Cancel → back to S2, buttons re-enabled.

### S4 — RESULT

| Variant | Icon | Headline | Sub-line |
|---|---|---|---|
| Sent | ✅ green | **Updated** | SO-00045 · Fabrication Completed |
| Queued | ⏳ amber | **Saved on phone** | Will send automatically when the connection returns. |
| Already done | ℹ️ blue | **Already completed** | SO-00045 is already in that status. |
| Rejected | ❌ red | **Not updated** | `<server message>` |

- Auto-returns to S1 after `auto_return_seconds` (default 3 s), with a visible countdown.
- Always has a "Scan next" button for impatient users.
- On "Queued", the queue badge increments immediately.

### S5 — QUEUE (bottom sheet)

```
┌───────────────────────────────────┐
│  Waiting to send (3)          ✕   │
├───────────────────────────────────┤
│ SO-00045   Fabrication Completed  │
│            ⏳ Waiting   10:31     │
├───────────────────────────────────┤
│ SO-00051   Fabrication In Prog.   │
│            ⏳ Waiting   10:33     │
├───────────────────────────────────┤
│ SO-00038   Fabrication Completed  │
│            ⚠ Rejected   10:12     │
│            "Order is now Delivered"│
├───────────────────────────────────┤
│ [ SEND NOW ]     [ Clear order cache ] │
└───────────────────────────────────┘
```

- Reachable by tapping the queue bar on S1/S2.
- Row tap → detail: full error, "Discard this change" (two-step confirm).
- "Send now" forces `syncNow(force=true)`, bypassing backoff.
- "Clear order cache" deletes cached order info only — **never** the queue.

### S6 — BLOCKED

Full-screen replacement of S2 when the order exists but nothing can be done:

```
┌───────────────────────────────────┐
│                                   │
│              🚫                   │
│                                   │
│   You cannot change this order    │
│                                   │
│   SO-00045 is "Delivered" and     │
│   your role has no status you     │
│   can set from here.              │
│                                   │
│  ┌─────────────────────────────┐  │
│  │        SCAN ANOTHER         │  │
│  └─────────────────────────────┘  │
└───────────────────────────────────┘
```

Reason codes drive the copy: `no_permission`, `no_workflow`, `final_state`, `cancelled`, `not_found`.

---

## 5. Client state machine

States: `BOOT`, `OFFLINE`, `SCAN`, `LOOKUP`, `ORDER`, `CONFIRM`, `APPLYING`, `RESULT`, `BLOCKED`, `ERROR`.

| From | Event | Guard | To | Action |
|---|---|---|---|---|
| BOOT | app loaded | — | LOOKUP(profile) | open IDB, register SW, fetch `my_profile`, prune cache |
| BOOT | no IDB | — | ERROR | show "browser not supported" |
| LOOKUP | profile ok | online | SCAN | start camera, start sync loop |
| LOOKUP | profile fails (network) | cached profile exists | SCAN | banner "offline", use cached profile |
| LOOKUP | profile fails (auth) | — | ERROR(auth) | show sign-in banner |
| SCAN | scan/type | non-empty | LOOKUP(order) | stop camera, beep |
| LOOKUP(order) | server ok | — | ORDER | cache payload, render |
| LOOKUP(order) | network fail | order cached & offline allowed | ORDER(offline) | render cached + warning |
| LOOKUP(order) | network fail | not cached | ORDER(unverified) | render number + profile actions + strong warning |
| LOOKUP(order) | network fail | offline disabled in Settings | SCAN | toast "No connection — try again" |
| LOOKUP(order) | `not_found`/`no_permission`/`cancelled` | — | BLOCKED | render reason |
| ORDER | tap action | 1+ transitions | CONFIRM | open modal |
| ORDER | no transitions | — | BLOCKED | reason `final_state`/`no_permission` |
| CONFIRM | cancel | — | ORDER | close modal |
| CONFIRM | yes | online | APPLYING | POST apply_status |
| CONFIRM | yes | offline | RESULT(queued) | enqueue, badge++ |
| APPLYING | ok | — | RESULT(sent) | update cache, beep |
| APPLYING | `conflict` & current==target | — | RESULT(already) | remove from cache queue |
| APPLYING | `conflict` other | — | RESULT(rejected) | show message |
| APPLYING | network fail | — | RESULT(queued) | enqueue |
| APPLYING | 403 | — | ERROR(auth) | banner, keep queue |
| RESULT | 3 s / tap | — | SCAN | reset, restart camera |

`S.busy` is a hard lock: while `APPLYING` is true, all scan and button input is ignored.

---

## 6. API contract

Base: `POST /api/method/scan_app.api.<method>` · `Content-Type: application/json` · header `X-Frappe-CSRF-Token`.

**Convention:** business errors return **HTTP 200** with `{"ok": false, "code": "...", "message": "..."}`. Only auth (`403`) and genuine server faults (`5xx`) use non-200. This keeps the client logic to one branch instead of parsing `_server_messages`.

### 6.1 `ping`

Request `{}` → Response `{"ok": true, "user": "a@b.com", "server_time": "2026-11-30 10:12:33"}`

Purpose: distinguish "wifi up, internet down" from real connectivity. `navigator.onLine` is not trusted.

### 6.2 `my_profile`

Request `{}`

```json
{
  "ok": true,
  "user": "ali@company.com",
  "full_name": "Ali Khan",
  "offline_enabled": true,
  "max_queue": 200,
  "auto_return_seconds": 3,
  "actions": [
    {"action": "Fabrication In Progress", "next_state": "Fabrication In Progress", "state": "Pending"},
    {"action": "Fabrication Completed",    "next_state": "Fabrication Completed",    "state": "Fabrication In Progress"}
  ],
  "server_time": "2026-11-30 10:12:33"
}
```

`actions` = every transition in the active Sales Order workflow whose `allowed` role is held by this user (or `"All"`). This is the **offline permission snapshot** — cached in IndexedDB and used only when offline. It is never authoritative; the server re-checks on every apply.

### 6.3 `scan_order`

Request `{"so": "SO-00045"}`

Success:

```json
{
  "ok": true,
  "server_time": "2026-11-30 10:12:33",
  "order": {
    "name": "SO-00045",
    "customer": "Al Noor Trading",
    "job_name": "Al Noor Tower - Phase 2",
    "cylinders": "12",
    "delivery_date": "02-12-2026",
    "transaction_date": "28-11-2026",
    "status": "To Deliver and Bill",
    "workflow_state": "Fabrication In Progress",
    "docstatus": 1,
    "modified": "2026-11-30 10:12:33.123456",
    "extra": [{"label": "PO No", "value": "PO-8891"}]
  },
  "transitions": [
    {
      "id": "dr6i0hvmio",
      "action": "Send for Engraving",
      "from_state": "Fabrication In Process",
      "to_state": "Engraving in Process",
      "to_docstatus": 0,
      "requires_confirm": true
    }
  ]
}
```

Errors: `not_found`, `no_permission`, `cancelled`, `no_workflow`, `invalid`.

Side effects: none (read-only). Client caches the whole response.

### 6.4 `apply_status`

Request:

```json
{
  "so": "KG2627070279",
  "transition_id": "dr6i0hvmio",
  "action": "Send for Engraving",
  "to_state": "Engraving in Process",
  "client_uuid": "0f2c9a1e-4b7d-4f2a-9c33-8e1a2b3c4d5e",
  "offline": 0,
  "device": "Mozilla/5.0 (Linux; Android 13) ...",
  "queued_at": null
}
```

`transition_id` is primary; `action` + `to_state` are the fallback (see 6.5).

Success:

```json
{
  "ok": true,
  "duplicate": false,
  "workflow_state": "Fabrication Completed",
  "order": { "...same shape as scan_order.order..." },
  "transitions": [ "...freshly computed..." ],
  "server_time": "2026-11-30 10:14:02"
}
```

Errors:

| code | meaning | extra fields |
|---|---|---|
| `invalid` | missing `so` / `transition` / `client_uuid` | — |
| `not_found` | order does not exist | — |
| `no_permission` | cannot read the order | — |
| `cancelled` | docstatus = 2 | — |
| `no_workflow` | no active workflow on Sales Order | — |
| `not_allowed` | transition not available to this user from current state | `current_state`, `requested_next_state`, `order` |
| `conflict` | transition exists in the workflow but not from the current state | `current_state`, `requested_next_state`, `order` |
| `rejected` | Frappe raised a validation error during save | `detail` |
| `server_error` | unexpected exception (logged to Error Log) | — |

`conflict` vs `not_allowed`:
- `conflict` = the action is real, the user may do it *somewhere*, but not from the state the order is in now (someone else moved it).
- `not_allowed` = the user's roles never permit this action.

The client treats `conflict` with `current_state == requested_next_state` as **success** (the work was already done by someone else).

**Idempotency:** `client_uuid` has a unique index on `Scan Audit Log`. A repeat returns `{"ok": true, "duplicate": true}` with the stored result and does **not** re-apply.

**Transaction safety:** `apply_workflow` runs inside `frappe.db.savepoint("scan_apply")`. On exception: rollback to savepoint, no audit row written, return `rejected`.

---

### 6.5 Transitions are the unit of work

The app never sends a **status**. It sends a **transition** — the edge, not the node.

A row from `get_transitions()` carries everything needed:

| field | real value | use |
|---|---|---|
| `name` | `dr6i0hvmio` | stable id — the API's primary key |
| `state` | `Fabrication In Process` | source state (shown as context only) |
| `action` | `Send for Engraving` | what the operator did |
| `next_state` | `Engraving in Process` | the button's big label |
| `allowed` | `Engraving User` | who may press it |
| `condition` | `null` | evaluated server-side by Frappe |
| `allow_self_approval` | `1` | already honoured by Frappe |

**Why transitions, not statuses**

- A status is just a label on a node. A transition is the only thing a user can actually *do*.
- `get_transitions()` returns only edges valid **from the current state** and **for this user's roles**, so a dead button cannot be rendered.
- Add a state in the Workflow builder → the buttons leading into it appear automatically. Zero code.
- Duplicate action names are naturally distinguished by `name` — your workflow has two `Send for Billing` edges, one for Accounts Manager and one for Production Manager.

**Resolution order on apply** (server side)

1. `transition_id` still present in the current transition list → use it.
2. else `action` + `to_state` match exactly one edge → use it (survives a workflow rebuild, so queued offline items don't die).
3. else `to_state` equals the order's current `workflow_state` → return `already_done`.
4. else → `not_allowed` (never permitted) or `conflict` (permitted, but not from here).

**Button label**

Default: big text = `to_state` (`ENGRAVING IN PROCESS`), small text = `action` (`Send for Engraving`). Operators read the outcome; supervisors read the action. A Settings field can flip the primary label to `action`.

**What the status is still used for**

1. Displaying "where it is now" on screen 2.
2. Detecting `already_done` when an order has moved while a phone was offline.
3. Deciding the confirm dialog's strength (`to_docstatus == 1` → "this submits and locks the order").

The status is context. The transition is the action.

## 7. Permission model

Three layers, in order:

1. **Read gate** — `frappe.has_permission("Sales Order", "read", doc)`. Respects User Permissions (company/branch restrictions) automatically.
2. **Transition gate** — `frappe.model.workflow.get_transitions(doc)`. Returns only transitions whose `allowed` role the user holds, valid from the *current* state, honouring `allow_self_approval`.
3. **Apply gate** — `frappe.model.workflow.apply_workflow(doc, action)` re-validates everything a second time. The app cannot bypass it.

`my_profile` only produces a **cached hint** for offline rendering. It is never used to authorise anything.

Phase 2 (optional, only if roles are too coarse): add a `User Permission`-style child table `allowed_workflow_actions` on User, intersected in layer 2.

---

## 8. Offline architecture

Four independent caches, each with one job:

| Layer | Tech | Holds | Survives |
|---|---|---|---|
| App shell | Service Worker `Cache API` | the `/scan` HTML (all CSS+JS inlined) | reload, offline, logout |
| Profile | IndexedDB `meta` | last `my_profile` | reload |
| Order info | IndexedDB `orders` | last 300 `scan_order` payloads, 7-day TTL | reload |
| Write queue | IndexedDB `queue` | pending `apply_status` calls | reload, logout, re-login |

**Why everything is inlined into one HTML file:** the Service Worker is registered at `/scan-sw.js` with `scope: "/scan"`, so it can only intercept requests under `/scan`. Inlining CSS and JS means the shell needs exactly **one** cached request and there are no cross-scope asset fetches to fail offline.

### 8.1 Online detection

`online = navigator.onLine && pingSucceeded`.

- `ping` is called on: boot, `online` event, `visibilitychange → visible`, every 20 s while online.
- `ping` timeout: 5 s. A timeout ⇒ offline.
- HTTP 403 from any call ⇒ **online but session dead** (different state: `needs_login`).

### 8.2 Scanning while offline

Three cases:

**A. Order is in cache (scanned in the last 7 days)**
Render the cached payload, grey "Offline copy — last seen HH:MM" strip, and buttons = cached `transitions` filtered to those still present in `my_profile.actions`. Confirming queues the change.

**B. Order not in cache**
Render the number with a red "Not verified" strip. Buttons = all `my_profile.actions`. Confirm text becomes: *"This will be checked when the connection returns. If the order is not in the right status, it will be rejected."* Queued, not applied.

**C. `allow_offline_queue` = 0 in Settings**
Scanning while offline shows: *"No connection. You cannot update orders right now."* Nothing is queued. (For sites that prefer hard blocking.)

### 8.3 Queue item schema (IndexedDB `queue`, keyPath `id`)

```js
{
  id: "0f2c9a1e-...",          // uuid v4 == client_uuid, idempotency key
  so: "SO-00045",
  transition: "Fabrication Completed",
  created_at: 1764500000000,   // Date.now(), ordering only
  attempts: 0,
  state: "pending",            // pending | retrying | failed | needs_login
  error: null,
  next_try_at: 0,
  device: "Mozilla/5.0 ..."    // truncated to 200 chars
}
```

### 8.4 Enqueue rules

- Reject if `queue.length >= max_queue` → "Too many changes waiting. Connect to the internet first."
- **Exact duplicate** (same `so` + same `transition` still pending) → do not add; toast "Already queued".
- **Same order, different transition** → allowed (ordered), but the confirm modal warns.
- Queue is FIFO by `created_at`. **Never** parallel — two changes to the same order must land in order.

### 8.5 Sync algorithm

```
syncNow(force = false):
  if syncing or !online: return
  syncing = true; renderBadge("sending")
  items = queue.sorted(created_at asc)
  for item in items:
      if item.state == "needs_login": continue
      if !force and item.next_try_at > now: continue
      result = sendOne(item)
      if result == "stop": break
  syncing = false; renderBadge(); renderQueue()

sendOne(item):
  try:
      res = POST apply_status(item, offline=1, queued_at=iso(item.created_at))
  catch network:
      item.attempts++; item.state="retrying"
      item.next_try_at = now + backoff(item.attempts)
      save(item); setOffline(); return "stop"
  catch auth(403):
      item.state="needs_login"; save(item); showLoginBanner(); return "stop"
  catch server(5xx):
      item.attempts++; item.next_try_at = now + backoff(...); save(item); return "next"

  if res.ok:                       delete(item); toast("SO updated"); return "done"
  if res.code == "conflict" and res.current_state == res.requested_next_state:
                                   delete(item); return "done"        // already done
  if res.code in [not_found, no_permission, cancelled, no_workflow,
                  not_allowed, conflict, rejected]:
      item.state = "failed"; item.error = res.message; save(item); return "next"
  if res.code == "duplicate":      delete(item); return "done"
```

`backoff(n) = min(60 s, 2 s × 2^(n-1)) × (1 + random(0..0.2))`

**Triggers for `syncNow`:** app boot, `online` event, tab becomes visible, every 20 s while online, immediately after enqueuing, and "Send now" in the queue sheet.

**Guarantees**
- At-least-once delivery (retries) + exactly-once effect (`client_uuid` unique index).
- Order preserved per order number.
- Failed items are never silently dropped; they stay visible until the user discards them.
- Queue survives reload, logout, re-login, app kill, phone reboot.

### 8.6 Session expiry during sync

Any `403` puts the queue into `needs_login` (items are kept, not lost) and shows a persistent banner. Tapping it goes to `/login?redirect-to=/scan`. After login the shell is re-fetched (network-first), `syncNow()` runs on boot, and the queue drains with a fresh CSRF token.

### 8.7 Service worker strategy

| Request | Strategy |
|---|---|
| `GET /scan` (navigation) | network-first → cache fallback → "Offline, open once while online" |
| everything else | not intercepted (API calls must fail fast so the app's own logic handles them) |

`skipWaiting` + `clients.claim`. Cache name is versioned (`scan-app-1.0.0`); old caches deleted on activate. Registration uses `updateViaCache: "none"` and `registration.update()` on boot.

### 8.8 Multi-tab / multi-instance

Two tabs can both sync. Safety comes from `client_uuid` idempotency, not from locking. A `localStorage` lock (`scan_sync_lock` with a 30 s expiry) reduces duplicate work but is not required for correctness.

### 8.9 Retention & quota

- `orders` pruned on boot: older than 7 days, and keep at most 300.
- `queue` never auto-pruned.
- On `QuotaExceededError`: toast "Phone storage full", open the queue sheet, offer "Clear order cache" (keeps queue).

---

## 9. Data model (server)

### 9.1 `Scan App Settings` (Single)

| Field | Type | Default | Purpose |
|---|---|---|---|
| `app_title` | Data | `Scan Order` | header text |
| `scan_hint` | Data | `Point at the barcode on the order` | text under camera |
| `job_name_field` | Data | `custom_job_name` | which SO field is the job name |
| `cylinder_qty_field` | Data | `custom_no_of_cylinders` | which SO field is the cylinder count |
| `extra_display_fields` | Small Text | *(empty)* | comma-separated fieldnames to show |
| `allow_manual_entry` | Check | 1 | show the text input |
| `allow_offline_queue` | Check | 1 | 0 = hard block when offline |
| `max_queue` | Int | 200 | queue cap |
| `auto_return_seconds` | Int | 3 | S4 auto-return delay |

### 9.2 `Scan Audit Log`

| Field | Type | Notes |
|---|---|---|
| `name` | — | `SCAN-{YYYY}-{#####}` |
| `sales_order` | Link → Sales Order | indexed, in list view |
| `transition` | Data | the action pressed |
| `from_state` | Data | |
| `to_state` | Data | in list view |
| `status` | Select | `Success` / `Duplicate` / `Rejected` / `Conflict` |
| `client_uuid` | Data | **unique index** — the idempotency key |
| `queued_offline` | Check | was it applied from the queue? |
| `queued_at` | Datetime | client timestamp (audit only, never trusted) |
| `synced_at` | Datetime | server time |
| `device` | Small Text | user agent, truncated |
| `error` | Small Text | populated for rejected |

Permissions: System Manager (full), Sales Manager (read).

---

## 10. Edge case matrix

| # | Scenario | Detection | Client behaviour | Server behaviour |
|---|---|---|---|---|
| 1 | Double tap on action button | `S.busy` lock | second tap ignored | — |
| 2 | Same barcode read twice by camera | 2.5 s debounce | ignored | — |
| 3 | Order already in target state | `transitions` empty | S6 "no status available" | — |
| 4 | Someone else moved the order while queued | `conflict` + `current_state == next_state` | treated as success, item removed | returns `conflict` |
| 5 | Someone else moved it to a *different* state | `conflict` | item marked failed, visible in queue | returns `conflict` with new state |
| 6 | Order cancelled | `cancelled` | S6 "cancelled" | refuses |
| 7 | User has no read permission on that company | `no_permission` | S6 "not your order" | refuses |
| 8 | No active workflow on Sales Order | `no_workflow` | S6 "no workflow" | returns `[]` transitions |
| 9 | User's role has no transitions anywhere | `my_profile.actions` empty | S6 "you cannot change statuses" | — |
| 10 | Session expired while queued | HTTP 403 | `needs_login`, banner, queue preserved | 403 |
| 11 | Offline, order never cached | network error + no cache | S2 with "Not verified" warning | — |
| 12 | Offline and `allow_offline_queue = 0` | setting | blocked with message | — |
| 13 | IndexedDB unavailable (private mode) | `openDB` fails | banner "offline saving unavailable", online-only mode | — |
| 14 | Camera permission denied | `getUserMedia` throws | note + manual entry | — |
| 15 | Browser has no `BarcodeDetector` | feature check | note + manual entry | — |
| 16 | Scanner returns a non-SO barcode | `not_found` | toast "not a Sales Order number" | returns `not_found` |
| 17 | Scanner appends newline / spaces | normalisation | stripped | normalised again |
| 18 | Lowercase input `so-45` | fallback lookup | — | case-insensitive retry |
| 19 | Queue full | `length >= max_queue` | refuse to enqueue | — |
| 20 | Two tabs syncing at once | `localStorage` lock | best-effort skip | idempotency makes it safe |
| 21 | Server 500 during apply | HTTP 5xx | item retried later, never lost | logged to Error Log |
| 22 | Frappe validation error on save | `rejected` | failed item with message | savepoint rollback |
| 23 | Phone clock wrong | — | `created_at` used only for ordering | server uses its own clock |
| 24 | App killed mid-queue | — | queue in IDB, resumes on next open | — |
| 25 | Same order queued twice, different actions | dedupe check | warn in confirm modal | applies in FIFO order |
| 26 | Workflow changed while phone was offline | `not_allowed` | item failed, message shown | rejects |
| 27 | User account disabled mid-queue | 403 | `needs_login` → login fails → queue stays | — |
| 28 | Storage quota exceeded | `QuotaExceededError` | toast + clear-cache option | — |

---

## 11. Security

- All authorisation server-side; the client only *renders* what the server allows.
- CSRF token sent as `X-Frappe-CSRF-Token`; Frappe validates it on every POST.
- No raw SQL with user input; order lookup goes through the ORM.
- `device` / `queued_at` are audit-only and truncated.
- Unique `client_uuid` prevents replay of the same write.
- Rate limit (optional, recommended): max 120 `apply_status` per user per hour via `frappe.rate_limiter`; returns `code: "rate_limited"`.

---

## 12. Limits & numbers

| Thing | Value |
|---|---|
| `apply_status` client timeout | 25 s |
| `ping` timeout | 5 s |
| ping interval | 20 s |
| backoff cap | 60 s |
| scan debounce | 2.5 s |
| orders cache TTL | 7 days |
| orders cache size | 300 |
| queue cap | 200 |
| result auto-return | 3 s |
| min button height | 64 px |
| min tap target | 48 px |
| base font | 18 px |

---

## 13. File layout

```
scan_app/
├── pyproject.toml
├── README.md
├── license.txt
└── scan_app/
    ├── __init__.py
    ├── hooks.py
    ├── modules.txt
    ├── patches.txt
    ├── utils.py                     # settings, field formatting, payload builder
    ├── api.py                       # ping, my_profile, scan_order, apply_status
    ├── scan_app/
    │   └── doctype/
    │       ├── scan_app_settings/
    │       └── scan_audit_log/
    └── www/
        ├── scan.py                  # login guard + boot JSON
        ├── scan.html                # the entire UI (CSS + JS inlined)
        ├── scan-sw.js               # service worker, scope /scan
        ├── scan-manifest.json
        ├── scan-icon.svg
        ├── scan-icon-192.png
        └── scan-icon-512.png
```

---

## 14. Build phases & acceptance criteria

**Phase 1 — server (day 1–2)**
`utils.py`, `api.py`, both doctypes.
✅ Acceptance: `curl` each endpoint; transitions match what the desk shows for the same user.

**Phase 2 — UI, online only (day 3–4)**
`scan.html`, `scan.py`, manifest, icons.
✅ Acceptance: scan → info → button → status actually changes in the desk; wrong user sees no buttons.

**Phase 3 — offline (day 5–7)**
Service worker, IndexedDB, queue, sync.
✅ Acceptance: airplane mode → 3 changes queued → kill app → reopen → still 3 → network on → all 3 apply within 30 s → desk shows all 3.

**Phase 4 — hardening (day 8–10)**
Edge cases 1–28, error copy, beeps/haptics, queue sheet, cache pruning.
✅ Acceptance: every row of §10 reproduced and behaving as specified.

**Phase 5 — pilot**
2 users, 1 phone each, 1 week. Review `Scan Audit Log` for anomalies.

---

## 15. Open decisions (need answers before Phase 1)

1. **Offline policy** — allow queuing when the order was never seen (case B), or block? (default: allow)
2. **Cylinder count source** — which field on Sales Order? (`custom_no_of_cylinders` assumed)
3. **Job name source** — which field? (`custom_job_name` assumed)
4. **Barcode content** — is it the SO name exactly, or a separate printed code that maps to it?
5. **Post-submit workflow** — are the Fabrication states on submitted orders (docstatus 1) or drafts? This determines whether `ignore_validate_update_after_submit` is needed.
