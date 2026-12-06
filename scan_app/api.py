import frappe
from frappe import _
from frappe.model.workflow import apply_workflow
from frappe.utils import cint, cstr, get_fullname, now_datetime

from scan_app.utils import (
	AUDIT_LOG,
	SALES_ORDER,
	allowed_role_ok,
	cfg,
	clean_error,
	current_state,
	fail,
	forward_transitions,
	get_workflow_for,
	ok_payload,
	parse_dt,
	resolve_order,
	role_suffix,
	state_index,
	transition_ids_for_user,
)


# ---------------------------------------------------------------- audit


def _log_audit(
	doc,
	action,
	from_state,
	to_state,
	status="Success",
	client_uuid=None,
	offline=0,
	device=None,
	queued_at=None,
	error=None,
):
	"""Write one audit row without ever breaking the workflow change."""
	frappe.db.savepoint("scan_audit")
	try:
		frappe.get_doc(
			{
				"doctype": AUDIT_LOG,
				"sales_order": doc.name,
				"transition": cstr(action)[:140],
				"from_state": cstr(from_state)[:140],
				"to_state": cstr(to_state)[:140],
				"status": status,
				# only successes carry the uuid, so a rejected retry is never
				# mistaken for an already-applied action
				"client_uuid": client_uuid or None,
				"queued_offline": 1 if cint(offline) else 0,
				"queued_at": parse_dt(queued_at),
				"synced_at": now_datetime(),
				"device": cstr(device)[:500],
				"error": cstr(error)[:500] if error else None,
			}
		).insert(ignore_permissions=True)
	except frappe.DuplicateEntryError:
		frappe.db.rollback(save_point="scan_audit")
	except Exception:
		frappe.db.rollback(save_point="scan_audit")
		frappe.log_error(title="Scan App: audit log write failed", message=frappe.get_traceback())


# ---------------------------------------------------------------- ping


@frappe.whitelist()
def ping():
	return {"ok": True, "user": frappe.session.user, "server_time": cstr(now_datetime())}


# ---------------------------------------------------------------- profile


def _profile_actions():
	"""Every transition this user can perform anywhere.

	Cached on the phone and used only to draw buttons while offline.
	The server still re-validates on every apply.
	"""
	workflow = get_workflow_for(SALES_ORDER)
	if not workflow:
		return []

	suffix = role_suffix()
	forward_only = bool(cint(cfg("forward_only")))
	roles = set(frappe.get_roles())
	idx = state_index(workflow)

	out, seen = [], set()
	for t in workflow.transitions:
		if cstr(t.allowed) not in roles:
			continue
		if not allowed_role_ok(t, suffix):
			continue
		to_idx = idx.get(cstr(t.next_state), 0)
		if forward_only and to_idx <= idx.get(cstr(t.state), 0):
			continue
		key = (cstr(t.action), cstr(t.next_state))
		if key in seen:
			continue
		seen.add(key)
		out.append(
			{
				"id": t.name,
				"action": cstr(t.action),
				"from_state": cstr(t.state),
				"to_state": cstr(t.next_state),
			}
		)
	return out


@frappe.whitelist()
def my_profile():
	return {
		"ok": True,
		"user": frappe.session.user,
		"full_name": get_fullname(frappe.session.user),
		"app_title": cstr(cfg("app_title")),
		"scan_hint": cstr(cfg("scan_hint")),
		"allow_manual_entry": 1 if cint(cfg("allow_manual_entry")) else 0,
		"offline_enabled": 1 if cint(cfg("allow_offline_queue")) else 0,
		"max_queue": cint(cfg("max_queue")) or 200,
		"confirm_before_apply": 1 if cint(cfg("confirm_before_apply")) else 0,
		"auto_return_seconds": cint(cfg("auto_return_seconds")) or 3,
		"actions": _profile_actions(),
		"server_time": cstr(now_datetime()),
	}


# ---------------------------------------------------------------- scan


@frappe.whitelist()
def scan_order(so=None):
	name = resolve_order(so)
	if not name:
		return fail(
			"not_found",
			_("No Sales Order with number {0}").format(cstr(so).strip() or "?"),
		)

	doc = frappe.get_doc(SALES_ORDER, name)

	if not frappe.has_permission(SALES_ORDER, "read", doc):
		return fail("no_permission", _("You cannot view this order."))

	if doc.docstatus == 2:
		return fail("cancelled", _("This order is cancelled."), order={"name": doc.name})

	payload = ok_payload(doc)
	if payload["meta"].get("reason") == "no_workflow":
		payload["meta"]["message"] = _("No workflow is set up for Sales Orders.")
	return payload


# ---------------------------------------------------------------- apply


def _resolve_transition(doc, transition_id, action, to_state):
	"""Find the transition the client is asking for, enforcing forward-only."""
	workflow = get_workflow_for(doc.doctype)
	if not workflow:
		return None, "no_workflow"

	current = current_state(doc, workflow)
	suffix = role_suffix()
	forward_only = bool(cint(cfg("forward_only")))

	all_from = [t for t in workflow.transitions if cstr(t.state) == current]
	steps, _ = forward_transitions(doc, workflow, forward_only=forward_only)
	allowed_ids = transition_ids_for_user(doc)

	def usable(t):
		return t.name in allowed_ids and allowed_role_ok(t, suffix)

	# 1. exact transition id (survives duplicate action names)
	if transition_id:
		for t in steps:
			if t.name == transition_id and usable(t):
				return t, None

	# 2. action, optionally narrowed by destination state
	if action:
		candidates = [t for t in steps if cstr(t.action) == cstr(action)]
		if to_state:
			exact = [t for t in candidates if cstr(t.next_state) == cstr(to_state)]
			if exact:
				candidates = exact
		permitted = [t for t in candidates if usable(t)]
		if permitted:
			return permitted[0], None
		if candidates:
			return None, "not_allowed"

	# 3. the work was already done by someone else
	if to_state and cstr(to_state) == current:
		return None, "already_done"

	# 4. a backwards edge exists but forward-only is on
	if any(cstr(t.action) == cstr(action) for t in all_from):
		return None, "rollback_blocked"
	if all_from and not steps:
		return None, "rollback_blocked"

	return None, "conflict"


def _transition_error(doc, code, to_state=None):
	current = cstr(doc.get("workflow_state"))
	extra = {"current_state": current, "requested_state": cstr(to_state or "")}

	if code == "no_workflow":
		return fail("no_workflow", _("No workflow is set up for Sales Orders."), **extra)
	if code == "already_done":
		return fail("already_done", _("This order is already in that status."), **extra)
	if code == "not_allowed":
		return fail(
			"not_allowed",
			_("Your role cannot set this status on this order."),
			**extra,
		)
	if code == "rollback_blocked":
		return fail(
			"rollback_blocked",
			_("This order can only move forward. Ask a manager to send it back."),
			**extra,
		)
	return fail(
		"conflict",
		_('This order is now "{0}". Scan it again.').format(current or "?"),
		**extra,
	)


@frappe.whitelist()
def apply_status(
	so=None,
	transition_id=None,
	action=None,
	to_state=None,
	client_uuid=None,
	offline=0,
	device=None,
	queued_at=None,
):
	name = cstr(so).strip()
	client_uuid = cstr(client_uuid).strip()

	if not name or not client_uuid or not (transition_id or action):
		return fail("invalid", _("Missing order number or status."))

	# ---- idempotency: same client_uuid is never applied twice
	existing = frappe.db.get_value(
		AUDIT_LOG, {"client_uuid": client_uuid}, ["sales_order"], as_dict=True
	)
	if existing:
		stored = cstr(existing.get("sales_order"))
		if stored and frappe.db.exists(SALES_ORDER, stored):
			payload = ok_payload(frappe.get_doc(SALES_ORDER, stored))
		else:
			payload = {"ok": True, "server_time": cstr(now_datetime())}
		payload["duplicate"] = True
		return payload

	resolved = resolve_order(name)
	if not resolved:
		return fail("not_found", _("No Sales Order with number {0}").format(name))

	doc = frappe.get_doc(SALES_ORDER, resolved)

	if not frappe.has_permission(SALES_ORDER, "read", doc):
		return fail("no_permission", _("You cannot view this order."))
	if doc.docstatus == 2:
		return fail("cancelled", _("This order is cancelled."))

	workflow = get_workflow_for(doc.doctype)
	from_state = current_state(doc, workflow)

	transition, code = _resolve_transition(doc, transition_id, action, to_state)
	if not transition:
		response = _transition_error(doc, code, to_state)
		# keep a trail of the attempts that matter (not plain double-taps)
		if code in ("rollback_blocked", "not_allowed", "conflict"):
			_log_audit(
				doc,
				action,
				from_state,
				to_state,
				status="Rejected",
				offline=offline,
				device=device,
				queued_at=queued_at,
				error=response.get("message"),
			)
		return response

	frappe.db.savepoint("scan_apply")
	try:
		# v16 signature: apply_workflow(doc_dict, action) — it re-reads from DB itself
		apply_workflow({"doctype": doc.doctype, "name": doc.name}, transition.action)
	except Exception as exc:
		frappe.db.rollback(save_point="scan_apply")
		frappe.log_error(
			title="Scan App: workflow apply failed",
			message=f"{doc.name} / {transition.action}\n\n{frappe.get_traceback()}",
		)
		_log_audit(
			doc,
			transition.action,
			from_state,
			transition.next_state,
			status="Rejected",
			offline=offline,
			device=device,
			queued_at=queued_at,
			error=clean_error(exc),
		)
		return fail("rejected", clean_error(exc))

	doc = frappe.get_doc(SALES_ORDER, doc.name)

	_log_audit(
		doc,
		transition.action,
		from_state,
		transition.next_state,
		status="Success",
		client_uuid=client_uuid,
		offline=offline,
		device=device,
		queued_at=queued_at,
	)

	# Date fields are stamped server-side by the Sales Order on_update hook
	# (gravures_custom.workflow_events.stamp_workflow_date_fields). That hook
	# fires because apply_workflow() ends in doc.save(), so the Desk action
	# button and the Scan App stamp the exact same fields.
	doc.reload()

	payload = ok_payload(doc)
	payload["duplicate"] = False
	return payload

@frappe.whitelist()
def get_workflow_actions():
    """Get workflow actions for Sales Order"""
    from gravures_custom.api.workflow_mapping import get_workflow_actions as _get

    return _get()


@frappe.whitelist()
def get_order_status_report(from_date, to_date, status=None, search=None):
    """Get Sales Orders for Order Status report (Customer portal).

    The portal page reads the orders through this endpoint instead of asking
    the browser for them with `frappe.client.get_list`. A client-side list
    query is checked against the field level permissions of the account: a
    field that sits above the account's permission level (`transaction_date`
    does, for one) answers "Not permitted" and the customer sees a red
    toast on the page.

    Here the server does the reading. A customer portal account gets the
    orders of the Customer records it is linked to, read with
    `ignore_permissions`; staff get the orders their own permissions allow.
    """
    from scan_app.permissions import allowed_customer_names, is_portal_customer

    SALES_ORDER = "Sales Order"

    # Base filters - same as Web Page
    filters = [
        ["docstatus", "in", [0, 1]],
        ["transaction_date", ">=", from_date],
        ["transaction_date", "<=", to_date],
        ["workflow_state", "!=", None],
    ]

    # Customer portal: only show orders for the logged-in customer
    portal_customer = is_portal_customer(frappe.session.user)
    if portal_customer:
        allowed_customers = allowed_customer_names(frappe.session.user)
        if not allowed_customers:
            return []
        filters.append(["customer", "in", allowed_customers])

    fields = [
        "name", "transaction_date", "customer_name", "custom_job_name", "custom_jobtype",
        "custom_no_of_cylinders", "custom_final_height", "custom_full_width",
        "custom_cylinder_tmm", "workflow_state", "status", "custom_proofing_start",
        "custom_artwork_approved", "custom_fabrication_start", "custom_engraving_start", "custom_closed"
    ]

    # A customer portal account reads the orders with ignore_permissions: the
    # query above already narrows them to its own Customer records. Staff
    # read them with their own permissions.
    orders = frappe.get_list(
        SALES_ORDER,
        fields=fields,
        filters=filters,
        order_by="transaction_date desc, name desc",
        limit_page_length=5000,
        ignore_permissions=portal_customer,
    )

    # Apply status filter (same rule as the Web Page)
    if status and status != "":
        filtered = []
        for so in orders:
            ds = so.workflow_state if so.workflow_state != "Ready for Billing" else (so.status or so.workflow_state)
            if ds == status:
                filtered.append(so)
        orders = filtered

    # Apply search filter
    if search and search.strip():
        term = search.strip().lower()
        orders = [so for so in orders if
            (so.name and term in so.name.lower()) or
            (so.custom_job_name and term in so.custom_job_name.lower())
        ]

    return orders


@frappe.whitelist()
def get_default_date_range():
    """Return the default date range for the Order Status report (last 6 months)."""
    from frappe.utils import add_days, today
    return {
        "from_date": add_days(today(), -180),
        "to_date": today(),
    }


@frappe.whitelist()
def get_allowed_customers():
    """Return list of customers the current user has permission to view."""
    user = frappe.session.user
    customers = frappe.get_all(
        "User Permission",
        filters={"user": user, "allow": "Customer"},
        pluck="for_value"
    )
    return customers or []

