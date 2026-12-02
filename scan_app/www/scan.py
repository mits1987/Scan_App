from urllib.parse import quote

import frappe
from frappe.utils import get_fullname

from scan_app.utils import cfg

no_cache = 1


def _csrf():
	try:
		from frappe.sessions import get_csrf_token

		return get_csrf_token()
	except Exception:
		return (frappe.local.session.data or {}).get("csrf_token") or ""


def _flag(name, default=0):
	try:
		return 1 if int(cfg(name) or 0) else 0
	except Exception:
		return default


def _int(name, default):
	try:
		return int(cfg(name) or 0) or default
	except Exception:
		return default


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=" + quote("/scan", safe="")
		raise frappe.Redirect

	boot = {
		"user": frappe.session.user,
		"full_name": get_fullname(frappe.session.user),
		"csrf_token": _csrf(),
		"title": cfg("app_title"),
		"hint": cfg("scan_hint"),
		"manual": _flag("allow_manual_entry", 1),
		"offline": _flag("allow_offline_queue", 1),
		"max_queue": _int("max_queue", 200),
		"auto_return": _int("auto_return_seconds", 3),
		"confirm": _flag("confirm_before_apply", 1),
	}

	context.boot_json = frappe.as_json(boot).replace("<", "\\u003c")
	context.page_title = boot["title"]
	context.no_cache = 1
	return context
