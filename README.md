# Scan App

A one-screen, installable web app for the shop floor. A worker scans a Sales
Order barcode, sees the job details, and taps the workflow step their role
allows.

Designed for Android + Chrome, installed from the browser as a PWA. No Play
Store, no native build.

---

## What it does

- **Scan or type** a Sales Order number. The camera fills the field; the number
  can also be typed, or entered by a Bluetooth scanner acting as a keyboard.
  The Code128 barcode on the Job Card print encodes the Sales Order number,
  which is exactly what the app looks up.
- **Shows the order**: job name, customer, job type, cylinder count, and the
  specification fields you configure.
- **Shows who is signed in.** The logged-in user's name sits in the header next
  to the sign-out button, on every screen, so nobody applies a status change
  under the wrong name.
- **Offers exactly the transitions the desk offers.** The buttons come from
  Frappe's own `get_transitions()` — the same role and state rules the desk
  uses — so the phone and the desk can never disagree. The first button is the
  forward step, the rest sit below it. When no step belongs to this user, the
  buttons are replaced by a "Waiting for <role>" note.
- **Queues offline**. If the network drops, the action is stored in IndexedDB
  and sent automatically when the connection returns.
- **Writes an audit trail** to `Scan Audit Log`.

Statuses are never hardcoded. The app asks Frappe's `get_transitions()` what is
allowed, so adding or renaming a workflow step needs no code change.

---

## Requirements

| Item | Requirement |
|---|---|
| Frappe | v15 or v16 |
| ERPNext | Required (Sales Order + Workflow) |
| Python | 3.10+ |
| HTTPS | Required for camera and service worker |
| Browser | Chrome on Android (Chrome 83+ for `BarcodeDetector`) |

---

## Install

```bash
cd ~/frappe-bench
bench get-app https://github.com/mits1987/Scan_App
bench --site your-site install-app scan_app
bench --site your-site clear-cache
```

Then open `https://your-site/scan`.

---

## Setup

### 1. Scan App Settings

Open **Scan App Settings** in the desk.

| Setting | Default | Meaning |
|---|---|---|
| App Title | Scan Order | Shown in the header and as the installed app name |
| Scan Hint | Point the camera at the barcode | Text under the scan button |
| Job Name Field | `custom_job_name` | Sales Order field shown as the headline |
| Job Type Field | `custom_jobtype` | Shown next to the customer |
| Cylinder Qty Field | `custom_no_of_cylinders` | Shown as the big number |
| Specification Fields | 8 fieldnames | One per line; labels come from ERPNext |
| Allowed Role Suffix | *(empty)* | Leave empty to offer exactly the same transitions as the desk. Set it to e.g. `User` to lock the phone to shop-floor roles only. |
| Forward Only | off | Set to on to hide the backwards transitions (e.g. sending an order back to Open). Off means the phone offers the same backwards steps as the desk. |
| Allow Offline Queue | on | Queue actions when offline |
| Max Queued Actions | 200 | Refuses new queue entries beyond this |
| Allow Manual Entry | on | Show the text input |
| Ask Before Applying | on | Confirm sheet before changing status |
| Auto Return (seconds) | 3 | Return to the scanner after success |

Field labels are read from ERPNext at runtime. Renaming "Circum" to
"Circumference" in Customize Form updates the app without a redeploy.

### 2. Roles

The app uses Frappe's own rule. A transition is offered when

1. the logged-in user holds the transition's **allowed role**, and
2. the transition leaves the order's **current workflow state**, and
3. the transition's conditions pass (including self-approval rules).

That is exactly the rule the desk uses, so **the phone and the desk always
offer the same buttons**. A Production Manager sees `Send for Billing`, an
Accounts Manager sees `Send for Billing`, a Proofing User sees `Send for
Proofing` — and nothing else once the order has left the proofing stage.

Two settings can narrow this when a site wants a locked-down phone:

| Setting | Effect |
|---|---|
| Allowed Role Suffix | Set to e.g. `User` to offer only shop-floor transitions and hide the manager ones. |
| Forward Only | Set to on to hide the backwards transitions (e.g. sending an order back to Open). |

Both are **off by default**, so out of the box the app is identical to the
desk. The server re-checks the real role and the real state on every apply,
so the phone can never bypass them — a stale screen is rejected, not applied.

### 3. Phone setup (once per device)

Do this while on WiFi, ideally as the supervisor:

1. Open `https://your-site/scan` in Chrome
2. Chrome menu → **Install app** (or **Add to Home screen**)
3. Launch from the icon
4. Log in — this registers the session on the device
5. Tap **SCAN ORDER** and allow the camera

After that the worker only taps the icon and points the camera.

---

## Offline behaviour

| Situation | What happens |
|---|---|
| Scan while offline, order cached | Card opens from IndexedDB, button queues the action |
| Scan while offline, order never seen | "Scan this order once while online first" |
| Action queued | Badge shows "N saved"; syncs when the connection returns |
| Sync hits a conflict | Action is moved to **Needs attention**, badge turns red |
| Network dies mid-request | Action is queued with the same `client_uuid`, so a retry cannot double-apply |

Every action carries a `client_uuid`. `Scan Audit Log.client_uuid` has a unique
index, so a retried request is recognised and returns the existing result
instead of applying twice.

---

## Audit log

`Scan Audit Log` records every successful transition:

| Field | Notes |
|---|---|
| Sales Order | Linked to the order |
| Status | `Success` or `Rejected` |
| Action / From / To | The transition that ran |
| User | Whoever applied it |
| Queued Offline | Was it applied from the offline queue |
| Queued At / Synced At | Time on the phone vs. time on the server |
| Device | User agent string |
| Client UUID | Unique; only set on successes |

Rejected attempts are logged only for the meaningful cases — a blocked rollback,
a role violation, or a conflict. Plain double-taps are not recorded.

---

## Edge cases handled

- Double-tap → button disabled + `client_uuid` idempotency
- Order moved by someone else → server rejects with `conflict`, app reloads
- Rollback attempt → `rollback_blocked`, "ask a manager to send it back"
- Session expired → redirect to login
- Page left open while the session changed → the app re-syncs the CSRF token
  and retries the request instead of showing "Could not reach the server"
- Phone re-logs in → the cached page is replaced by a fresh one, so the name
  in the header and the token in the request always belong to the current
  session
- Camera denied → falls back to typing, with a message
- `BarcodeDetector` unsupported → typing only, no dead button
- Queue full → refuses and asks for a connection
- Cancelled order → refused before the card is shown
- Missing cylinder count → shows "—" instead of breaking

---

## Uninstall

```bash
bench --site your-site uninstall-app scan_app
```

---

## Known constraints

- **`Fabrication User` is on no transition** in the default ERPNext setup, so
  no operator can move an order from *Open* to *Fabrication In Process*. That
  step is `Production Manager` only. If operators should start jobs from the
  phone, add that role to the transition in the Workflow.
- **`Send for Billing` submits the Sales Order** (`doc_status = 1`). It is
  offered to whichever roles the workflow allows for it (Accounts Manager, and
  Production Manager from some states), because the app mirrors the desk.
- **`Hold by Customer` is allowed to `All`**, which includes every logged-in
  user, so every user sees that button — same as in the desk.
- **Camera auto-start needs one prior grant.** Chrome will not show a permission
  prompt without a tap, so the first launch always needs one tap on SCAN ORDER.
