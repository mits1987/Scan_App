"""The job name on the portal's invoice and delivery pages.

The portal's invoice and delivery pages (`/invoices/<name>` and
`/shipments/<name>`) are ERPNext's `order` template, which prints the item's
description under the item code. For Kreativ's cylinders the description only
repeats the item code ("Engraving Cylinder Supplied"), so a customer cannot
tell the orders apart on the page.

The Tally print format ("EINVOICE TALLY") already solves this: it prints the
Sales Order with its dimensions and the job name instead. This does the same
on the web page - the Sales Order number with the dimensions on the first
line, the job name on the second.

Only the rendered page is changed: the document in the database is not
touched, and the print formats and the desk are not affected.

It is switched on per site with `portal_invoice_job_name` in the site's
site_config.json, so a site that has not approved it keeps the item
description.
"""

import frappe

# The per-site switch, read from the site's site_config.json.
JOB_NAME_CONF = "portal_invoice_job_name"

# The styles, kept next to the code that injects them.
CSS_PATH = ("scan_app", "public", "portal_job_name.css")

# The documents whose items carry a link to the Sales Order.
JOB_NAME_DOCTYPES = ("Sales Invoice", "Delivery Note")


def job_name_enabled():
	"""Is the job name shown on the portal's invoice and delivery pages?"""
	return bool(frappe.conf.get(JOB_NAME_CONF))


def job_name_css():
	"""The styles for the job name, inline so that the page gets them."""
	path = frappe.get_app_path(*CSS_PATH)
	with open(path, encoding="utf-8") as f:
		return "<style>{0}</style>".format(f.read())


def apply_job_names(context):
	"""Show the job name of the Sales Order instead of the item description.

	The portal's invoice and delivery pages print the item's description
	under the item code. For Kreativ's cylinders the description only repeats
	the item code, so the customer cannot tell the orders apart. The Tally
	print format ("EINVOICE TALLY") already prints the Sales Order with its
	dimensions and the job name instead - this does the same on the web page.
	"""
	doc = context.get("doc")
	if not doc or doc.get("doctype") not in JOB_NAME_DOCTYPES:
		return

	links = [(item, sales_order_of(item, doc)) for item in doc.get("items") or []]
	names = {name for _, name in links if name}
	if not names:
		return

	orders = {
		order.name: order
		for order in frappe.db.get_values(
			"Sales Order",
			{"name": ("in", list(names))},
			[
				"name",
				"customer",
				"custom_job_name",
				"custom_final_height",
				"custom_full_width",
			],
			as_dict=True,
		)
	}

	for item, name in links:
		if not name:
			continue

		order = orders.get(name)
		if not order:
			continue

		# a customer only ever sees the job names of their own orders
		if doc.get("customer") and order.customer and order.customer != doc.get("customer"):
			continue

		text = job_name_text(order)
		if text:
			item.description = text


def sales_order_of(item, doc):
	"""The Sales Order an item came from."""
	for field in ("sales_order", "against_sales_order"):
		if item.get(field):
			return item.get(field)

	# some delivery notes carry the order on the document itself
	return doc.get("custom_sales_order") or doc.get("sales_order")


def job_name_text(order):
	"""The Sales Order and the job name, the way the Tally print format shows them."""
	lines = []

	dimensions = dimension_text(order)
	if dimensions:
		lines.append("{0} | {1}".format(order.name, dimensions))

	job_name = clean(order.custom_job_name)
	if job_name:
		lines.append("Job: {0}".format(job_name))

	if not lines:
		return ""

	# the template prints the description as plain text, so the line break
	# has to survive html2text - it keeps <br> as a newline
	return "<br>".join(lines)


def dimension_text(order):
	"""The final height and the full width of the cylinder."""
	height = order.get("custom_final_height")
	width = order.get("custom_full_width")
	if not height and not width:
		return ""

	return "{0} × {1}".format(height or "", width or "")


def clean(value):
	"""The job names carry stray spaces and thin spaces - tidy them up."""
	return " ".join((value or "").split())
