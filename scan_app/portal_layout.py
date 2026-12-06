"""The wide page layout for the customer portal.

Frappe's website layout wraps a page in a `.container` and then wraps the
content in a second one, so a portal page used well under half of a wide
screen - at 1440px the content was 982px. The wide layout drops the inner
container, lets the page container grow and gives the content column the
space that is left over after the sidebar.

It is off by default and switched on per site, because the app directory is
shared by every site: add this to the site's site_config.json to turn it on

    "portal_dashboard_wide_layout": 1

The hook applies to every page of the customer portal - the portal home, the
list pages behind Invoices and Shipments, the Order Status page - not just
the dashboard, so the portal looks the same wherever the customer walks.

It also carries the job name on the portal's invoice and delivery pages; see
`scan_app/portal_job_name.py`.
"""

import frappe

from scan_app.portal_job_name import apply_job_names, job_name_css, job_name_enabled

# The per-site switch, read from the site's site_config.json.
WIDE_LAYOUT_CONF = "portal_dashboard_wide_layout"

# The styles, kept next to the code that injects them.
CSS_PATH = ("scan_app", "public", "portal_wide.css")


def wide_layout_enabled():
	"""Is the wide page layout switched on for this site?"""
	return bool(frappe.conf.get(WIDE_LAYOUT_CONF))


def update_website_context(context):
	"""Give the customer's pages the wide layout and the job names.

	Frappe runs this hook for every website page that is rendered through
	its templates: the portal home, the list pages behind Invoices and
	Shipments, and the Order Status web page alike.
	"""
	if not is_portal_page(context):
		return {}

	updates = {}
	head_include = context.get("head_include") or ""

	if wide_layout_enabled():
		# `full_width` drops the inner `.container`; the class lets the styles
		# widen the outer one and give the content column the full width.
		updates["full_width"] = True
		updates["body_class"] = " ".join(
			part for part in (context.get("body_class"), "portal-wide") if part
		)
		head_include += wide_css()

	if job_name_enabled():
		apply_job_names(context)
		head_include += job_name_css()

	if head_include:
		updates["head_include"] = head_include

	return updates


def is_portal_page(context):
	"""Is this one of the customer's pages?"""
	# the portal home, and every page that carries the portal sidebar
	return context.get("path") == "portal" or bool(context.get("show_sidebar"))


def wide_css():
	"""The wide layout's styles, inline so that every portal page gets them.

	Inline rather than a stylesheet link: the portal pages are rendered by
	Frappe's own templates, which do not load an app's assets.
	"""
	path = frappe.get_app_path(*CSS_PATH)
	with open(path, encoding="utf-8") as f:
		return "<style>{0}</style>".format(f.read())
