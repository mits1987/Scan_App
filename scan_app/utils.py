import frappe
from frappe import _
from frappe.model.workflow import get_transitions, get_workflow_name
from frappe.utils import cint, cstr, flt, get_datetime, now_datetime

SALES_ORDER = "Sales Order"
AUDIT_LOG = "Scan Audit Log"
SETTINGS = "Scan App Settings"

DEFAULT_SPEC_FIELDS = "\n".join(
	[
		"custom_design_hight",
		"custom_design_width",
		"custom_final_height",
		"custom_cylinder_diameter",
		"custom_final_dia",
		"custom_ms_dia",
		"custom_additional_width",
		"custom_material_width",
	]
)

DEFAULTS = frappe._dict(
	app_title="Scan Order",
	scan_hint="Point the camera at the barcode",
	job_name_field="custom_job_name",
	job_type_field="custom_jobtype",
	cylinder_qty_field="custom_no_of_cylinders",
	spec_fields=DEFAULT_SPEC_FIELDS,
	# Empty suffix = no restriction: the Scan App then offers exactly the
	# transitions the Desk offers (Frappe only checks role membership).
	# Set it to e.g. "User" to lock the shop-floor phone to shop-floor roles.
	allowed_role_suffix="",
	# 0 = the Scan App offers the same transitions as the Desk, including
	# the ones that move an order backwards. Set to 1 to keep the phone
	# forward-only.
	forward_only=0,
	allow_manual_entry=1,
	allow_offline_queue=1,
	max_queue=200,
	confirm_before_apply=1,
	auto_return_seconds=3,
)


# ---------------------------------------------------------------- settings


def get_settings():
	try:
		return frappe.get_cached_doc(SETTINGS)
	except Exception:
		return DEFAULTS


def cfg(name, default=None):
	"""Read one setting, falling back to the shipped default when blank."""
	doc = get_settings()
	value = doc.get(name) if hasattr(doc, "get") else None
	if value in (None, ""):
		return DEFAULTS.get(name, default)
	return value


def spec_fieldnames():
	raw = cstr(cfg("spec_fields") or DEFAULT_SPEC_FIELDS)
	out = []
	for line in raw.replace(",", "\n").splitlines():
		fieldname = line.strip()
		if fieldname and fieldname not in out:
			out.append(fieldname)
	return out


# ---------------------------------------------------------------- workflow


def get_workflow_for(doctype=SALES_ORDER):
	"""The active Workflow document for a doctype, or None."""
	name = get_workflow_name(doctype)
	if not name:
		return None
	try:
		return frappe.get_cached_doc("Workflow", name)
	except Exception:
		return None


def state_index(workflow):
	"""Map state name -> position in the Workflow Document State table (idx)."""
	out = {}
	if not workflow:
		return out
	for row in workflow.states:
		out[cstr(row.state)] = cint(row.idx)
	return out


def doc_status_of(workflow, state):
	for row in workflow.states:
		if cstr(row.state) == cstr(state):
			return cint(row.doc_status)
	return 0


def current_state(doc, workflow):
	if not workflow:
		return ""
	return cstr(doc.get(workflow.workflow_state_field))


def role_suffix():
	"""Configured role suffix filter ("" = no filter -> same as the Desk)."""
	return cstr(cfg("allowed_role_suffix") or "").strip()


def allowed_role_ok(transition, suffix):
	"""True when the transition's role may use it.

	Frappe's Desk only checks role membership (``transition.allowed in
	frappe.get_roles()``).  With an empty suffix the Scan App behaves exactly
	the same; set a suffix (e.g. "User") to restrict the shop-floor phone to
	shop-floor roles only.
	"""
	suffix = cstr(suffix or "").strip().lower()
	if not suffix:
		return True
	role = cstr(getattr(transition, "allowed", "") or "").strip().lower()
	return bool(role) and role.endswith(suffix)


def forward_transitions(doc, workflow, forward_only=True):
	"""Every transition leaving the current state, optionally forward-only."""
	if not workflow:
		return [], 0
	idx = state_index(workflow)
	current = current_state(doc, workflow)
	cur_idx = idx.get(current, 0)
	out = []
	for t in workflow.transitions:
		if cstr(t.state) != current:
			continue
		to_idx = idx.get(cstr(t.next_state))
		if to_idx is None:
			continue
		if forward_only and to_idx <= cur_idx:
			continue
		out.append(t)
	return out, cur_idx


def user_has_role_for_transition(transition):
	"""Check if the current user has the role required by this transition."""
	required_role = cstr(getattr(transition, "allowed", "") or "").strip()
	if not required_role:
		return False
	# Check if current user has this role
	user_roles = set(frappe.get_roles())
	return required_role in user_roles


def transition_ids_for_user(doc):
	"""Names of transitions this user may apply right now, based on their actual roles."""
	try:
		all_transitions = get_transitions(doc)
		allowed = set()
		for t in all_transitions:
			if t.get("name") and user_has_role_for_transition(t):
				allowed.add(t.get("name"))
		return allowed
	except Exception:
		return set()


def _step(t, workflow, idx, allowed):
	to_docstatus = doc_status_of(workflow, t.next_state)
	return {
		"id": t.name,
		"action": cstr(t.action),
		"from_state": cstr(t.state),
		"to_state": cstr(t.next_state),
		"to_docstatus": to_docstatus,
		"submits": 1 if to_docstatus == 1 else 0,
		"allowed": 1 if allowed else 0,
		"required_role": cstr(t.allowed),
		"chain_from": idx.get(cstr(t.state), 0),
		"chain_to": idx.get(cstr(t.next_state), 0),
	}


def compute_next(doc):
	"""The transitions this user may apply to this document.

	Returns (next, next_locked, meta, steps)

	next        the primary step THIS user may take, or None
	next_locked a step someone else must take, or None (context only)
	meta        {"reason": ..., "current": ...}
	steps       EVERY step this user may take - the same set the Desk shows
				in the workflow dropdown

	The allowed set is computed exactly like Frappe's own
	``frappe.model.workflow.get_transitions``: same state filter, same role
	check, same transition conditions.  The only extra rule is the optional
	``allowed_role_suffix`` / ``forward_only`` settings, both off by default.
	"""
	workflow = get_workflow_for(doc.doctype)
	if not workflow:
		return None, None, {"reason": "no_workflow", "current": ""}, []

	current = current_state(doc, workflow)
	idx = state_index(workflow)
	if current not in idx:
		return None, None, {"reason": "unknown_state", "current": current}, []

	forward_only = bool(cint(cfg("forward_only")))
	steps, cur_idx = forward_transitions(doc, workflow, forward_only=forward_only)

	if not steps:
		# a state can have outgoing edges that are all backwards (e.g. Hold -> Open)
		leaving = [t for t in workflow.transitions if cstr(t.state) == current]
		return None, None, {
			"reason": "no_forward_step" if leaving else "final_state",
			"current": current,
		}, []

	allowed_ids = transition_ids_for_user(doc)
	suffix = role_suffix()

	mine = [t for t in steps if t.name in allowed_ids and allowed_role_ok(t, suffix)]
	others = [t for t in steps if t.name not in allowed_ids]

	if mine:
		# One button per action, exactly like the Desk's workflow dropdown.
		# The Sales Order workflow has two transitions for some actions (one
		# per role) that lead to the same state - the Desk shows a single
		# entry and Frappe applies the LAST matching transition, so keep
		# that one here too.
		unique = {}
		for t in mine:
			unique[(cstr(t.action), cstr(t.next_state))] = t
		unique_steps = list(unique.values())

		# Primary = the forward destination closest to the current state,
		# falling back to the closest destination overall.
		def rank(t):
			to_idx = idx.get(cstr(t.next_state), 0)
			return (0 if to_idx > cur_idx else 1, abs(to_idx - cur_idx))

		unique_steps.sort(key=rank)

		return (
			_step(unique_steps[0], workflow, idx, True),
			None,
			{"reason": "ok", "current": current},
			[_step(t, workflow, idx, True) for t in unique_steps],
		)

	if others:
		# Nothing for this user: show who is expected to act.
		unique = {}
		for t in others:
			unique[(cstr(t.action), cstr(t.next_state))] = t
		locked_steps = list(unique.values())
		best_state = cstr(
			min(
				locked_steps,
				key=lambda t: abs(idx.get(cstr(t.next_state), 0) - cur_idx),
			).next_state
		)
		group = [t for t in locked_steps if cstr(t.next_state) == best_state]
		return None, _step(group[0], workflow, idx, False), {
			"reason": "not_yours",
			"current": current,
		}, []

	return None, None, {"reason": "no_action", "current": current}, []


# ---------------------------------------------------------------- payload


def has_field(doc, fieldname):
	if not fieldname:
		return False
	try:
		return doc.meta.has_field(fieldname)
	except Exception:
		return False


def compact_number(value):
	"""510.0 -> '510', 162.34 -> '162.34'. Shop-floor screens don't need .00."""
	try:
		number = flt(value)
	except Exception:
		return cstr(value)
	if number == int(number):
		return cstr(int(number))
	return ("%.3f" % number).rstrip("0").rstrip(".")


def field_value(doc, fieldname):
	if not has_field(doc, fieldname):
		return ""
	value = doc.get(fieldname)
	if value in (None, ""):
		return ""
	df = doc.meta.get_field(fieldname)
	if df and df.fieldtype in ("Float", "Int", "Currency", "Percent"):
		return compact_number(value)
	if df:
		try:
			return cstr(frappe.format(value, df))
		except Exception:
			pass
	return cstr(value)


def order_payload(doc):
	workflow = get_workflow_for(doc.doctype)
	next_step, next_locked, meta, steps = compute_next(doc)

	specs = []
	for fieldname in spec_fieldnames():
		label = fieldname
		if has_field(doc, fieldname):
			label = doc.meta.get_label(fieldname) or fieldname
		specs.append(
			{
				"fieldname": fieldname,
				"label": label,
				"value": field_value(doc, fieldname),
			}
		)

	current = current_state(doc, workflow)
	order = {
		"name": doc.name,
		"customer": cstr(doc.get("customer_name") or doc.get("customer") or ""),
		"job_name": field_value(doc, cfg("job_name_field") or "custom_job_name"),
		"job_type": field_value(doc, cfg("job_type_field") or "custom_jobtype"),
		"cylinders": field_value(doc, cfg("cylinder_qty_field") or "custom_no_of_cylinders"),
		"delivery_date": field_value(doc, "delivery_date"),
		"docstatus": doc.docstatus,
		"workflow_state": current,
		"state_idx": state_index(workflow).get(current, 0),
		"modified": cstr(doc.modified),
		"specs": specs,
	}

	return order, next_step, next_locked, meta, steps


# ---------------------------------------------------------------- helpers


def resolve_order(value):
	"""Turn a scanned/typed string into an existing Sales Order name, or None."""
	raw = cstr(value or "").strip()
	raw = raw.replace("\n", "").replace("\r", "").replace("\t", "").strip()
	if not raw:
		return None

	for candidate in (raw, raw.upper()):
		if frappe.db.exists(SALES_ORDER, candidate):
			return candidate

	# case-insensitive equality with LIKE wildcards escaped
	escaped = raw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
	return frappe.db.get_value(SALES_ORDER, {"name": ("like", escaped)}, "name")


def parse_dt(value):
	if not value:
		return None
	try:
		text = cstr(value).replace("T", " ").replace("Z", "")
		return get_datetime(text.split("+")[0].strip())
	except Exception:
		return None


def clean_error(exc):
	"""Turn a Frappe exception into a short sentence a worker can read."""
	message = cstr(getattr(exc, "message", "") or exc)
	message = message.replace("<br>", " ").replace("\n", " ").strip()
	if len(message) > 300:
		message = message[:297] + "..."
	return message or _("Something went wrong. Try again.")


def fail(code, message, **extra):
	out = {"ok": False, "code": code, "message": message}
	out.update(extra)
	return out


def ok_payload(doc):
	order, next_step, next_locked, meta, steps = order_payload(doc)
	return {
		"ok": True,
		"order": order,
		"next": next_step,
		"steps": steps,
		"next_locked": next_locked,
		"meta": meta,
		"server_time": cstr(now_datetime()),
	}
