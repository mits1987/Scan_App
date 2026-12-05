"""The customer portal home page.

Frappe's own portal page (`frappe/www/portal.html`) opens with the words
"Welcome to the Portal". This app replaces that home view with the customer
dashboard: the last 6 months of orders, closed orders, open / not billed
orders and the on-time delivery ratio.

The numbers are not computed here. They come from a Frappe Insights chart, so
an administrator can edit the definition - the query, the measures, the date
window - in the Insights UI without touching any code. The chart is saved
with `visibility = "Everyone"` and `run_as_owner = 0`, so it runs as the
reader: Insights reads Sales Order through `frappe.get_list`, and Frappe's
User Permissions - plus the row scoping in `scan_app/permissions.py` - narrow
the rows to the customer that is signed in. A customer therefore only ever
sees their own numbers.

The `?doctype=` branch is untouched: it still renders Frappe's standard list
page, so `/portal?doctype=Sales Order` keeps working.

A site without the Insights chart keeps Frappe's own portal home, so the
dashboard appears only where it has been built.

## Wide page layout

Frappe's website layout wraps the page in a `.container` and then wraps the
content in a second one, so a portal page uses well under half of a wide
screen. The wide layout drops the inner container and lets the page use the
full width.

It is off by default and switched on per site, because the app directory is
shared by every site: add this to the site's `site_config.json` to turn it on

    "portal_dashboard_wide_layout": 1
"""

import frappe
from frappe import _
from frappe.utils import add_months, format_date, getdate
from frappe.www import portal as core_portal

no_cache = 1

# The Insights chart the dashboard reads.
CHART_NAME = "portal-order-status-6m-chart"

# The window the dashboard shows. The chart's own query carries the same
# window; this only labels it.
WINDOW_MONTHS = 6

# Per-site switch for the wide page layout, read from the site's
# site_config.json. See the module docstring.
WIDE_LAYOUT_CONF = "portal_dashboard_wide_layout"

# How each measure of the chart is presented. The key is the chart's own id
# for the measure, so renaming a measure in Insights keeps the card working.
CARDS = {
	"orders": {"label": _("Orders"), "hint": _("Sales orders raised")},
	"closed": {"label": _("Closed Orders"), "hint": _("Completed or closed")},
	"open": {"label": _("Open / Not Billed"), "hint": _("Still in progress")},
	"ontime": {
		"label": _("On-time Delivery"),
		"hint": _("Closed within 7 days of artwork approval"),
	},
}


def get_context(context, **dict_params):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/portal"
		raise frappe.Redirect

	core_portal.get_context(context, **dict_params)

	if wide_layout_enabled():
		# `full_width` drops the inner `.container`; the class lets the styles
		# widen the outer one and give the content column the full width.
		context.full_width = True
		context.body_class = " ".join(
			part for part in (context.body_class, "portal-wide") if part
		)

	if frappe.local.form_dict.doctype:
		return context

	context.dashboard = get_dashboard()

	return context


def wide_layout_enabled():
	"""Is the wide page layout switched on for this site?"""
	return bool(frappe.conf.get(WIDE_LAYOUT_CONF))


def get_dashboard():
	"""The dashboard's numbers, as the signed-in customer may read them."""
	dashboard = {"cards": [], "period": period_label(), "available": False}

	try:
		from insights.api.view import get_chart_data

		data = get_chart_data(chart=CHART_NAME)
	except (ImportError, frappe.DoesNotExistError):
		# Insights is not installed here, or the chart was never created.
		return dashboard
	except frappe.PermissionError:
		# The reader may not read the chart. There is nothing to show them.
		return dashboard
	except Exception:
		frappe.log_error(title="Portal dashboard")
		return dashboard

	if data.get("not_permitted"):
		# The reader may open the chart but not read the rows behind it.
		return dashboard

	dashboard["available"] = True
	dashboard["cards"] = build_cards(data)

	return dashboard


def build_cards(data):
	"""The cards, in the order the chart lists its measures."""
	chart = data.get("chart") or {}
	columns = (chart.get("config") or {}).get("number_columns") or []
	rows = data.get("rows") or []
	row = rows[0] if rows else {}

	cards = []
	for column in columns:
		name = column.get("measure_name") or column.get("id")
		meta = CARDS.get(column.get("id")) or {}
		cards.append(
			{
				"id": column.get("id"),
				"label": meta.get("label") or name,
				"hint": meta.get("hint"),
				"value": format_value(row.get(name), column.get("format")),
			}
		)

	return cards


def format_value(value, number_format):
	"""The value of a card, as the customer reads it."""
	if value is None:
		# A ratio with nothing behind it has no value to show.
		return "—"

	if number_format == "percent":
		return "{0:.1f}%".format(float(value) * 100)

	try:
		return "{0:,}".format(int(value))
	except (TypeError, ValueError):
		return str(value)


def period_label():
	"""The dates the dashboard covers."""
	today = getdate()
	start = add_months(today, -WINDOW_MONTHS)

	return "{0} - {1}".format(
		format_date(start, "d MMM YYYY"), format_date(today, "d MMM YYYY")
	)
