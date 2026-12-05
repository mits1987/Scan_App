"""Create the customer portal dashboard in Frappe Insights.

The portal home page (`scan_app/www/portal.py`) reads its numbers from an
Insights chart. This module creates that chart - and the query and the
dashboard behind it - on a site, so the dashboard is a real Insights artifact
that an administrator can open and edit, rather than a query hardcoded in
Python.

Run it with:

    bench --site <site> execute scan_app.portal_dashboard.build

The chart is saved with `visibility = "Everyone"` and `run_as_owner = 0`, so
it runs as the reader: Insights reads Sales Order through `frappe.get_list`,
and Frappe's User Permissions - plus the row scoping in
`scan_app/permissions.py` - narrow the rows to the customer that is signed in.

The script is idempotent: running it again updates the artifacts in place.
"""

import json

import frappe

# The window the dashboard shows.
MONTHS = 6

WORKBOOK_TITLE = "Portal"

# Insights keys its build-cycle guard by name alone, not by doctype, so the
# query, the chart and the dashboard must each have a name of their own.
QUERY = "portal-order-status-6m-query"
CHART = "portal-order-status-6m-chart"
DASHBOARD = "portal-order-status-6m"

# ---------------------------------------------------------------- query ----
# The status the Order Status page shows: workflow_state, except that
# "Ready for Billing" shows the ERPNext order status (Closed/Completed/
# To Bill/To Deliver/...). Same rule, so the dashboard and the table agree.
OPERATIONS = [
	{
		"type": "source",
		"table": {"type": "table", "data_source": "Site DB", "table_name": "tabSales Order"},
	},
	{
		"type": "filter_group",
		"logical_operator": "And",
		"filters": [
			{"column": {"column_name": "docstatus", "type": "column"}, "operator": "in", "value": [0, 1]},
			{"column": {"column_name": "workflow_state", "type": "column"}, "operator": "!=", "value": None},
			{
				"expression": {
					"type": "expression",
					"expression": "transaction_date.between(date_sub(today(), 6, 'month'), today())",
				}
			},
		],
	},
	{
		"type": "mutate",
		"new_name": "display_status",
		"data_type": "String",
		"expression": {
			"type": "expression",
			"expression": "if_else(workflow_state == 'Ready for Billing', status, workflow_state)",
		},
	},
	{
		"type": "mutate",
		"new_name": "is_closed",
		"data_type": "Integer",
		"expression": {
			"type": "expression",
			"expression": "if_else((display_status == 'Closed') | (display_status == 'Completed'), 1, 0)",
		},
	},
	{
		"type": "mutate",
		"new_name": "is_cancelled",
		"data_type": "Integer",
		"expression": {
			"type": "expression",
			"expression": "if_else((display_status == 'Cancelled') | (display_status == 'Canceled'), 1, 0)",
		},
	},
	{
		"type": "mutate",
		"new_name": "is_open",
		"data_type": "Integer",
		"expression": {
			"type": "expression",
			"expression": "if_else((is_closed == 0) & (is_cancelled == 0), 1, 0)",
		},
	},
	{
		"type": "mutate",
		"new_name": "has_artwork",
		"data_type": "Integer",
		"expression": {
			"type": "expression",
			"expression": "if_else(custom_artwork_approved.isnull(), 0, 1)",
		},
	},
	{
		"type": "mutate",
		"new_name": "days_to_close",
		"data_type": "Integer",
		"expression": {
			"type": "expression",
			"expression": "date_diff(custom_closed, custom_artwork_approved, 'day')",
		},
	},
	{
		"type": "mutate",
		"new_name": "is_on_time",
		"data_type": "Integer",
		"expression": {
			"type": "expression",
			"expression": (
				"if_else((is_closed == 1) & (has_artwork == 1) "
				"& (days_to_close >= 0) & (days_to_close <= 7), 1, 0)"
			),
		},
	},
	{
		"type": "select",
		"column_names": [
			"name",
			"display_status",
			"is_closed",
			"is_cancelled",
			"is_open",
			"has_artwork",
			"days_to_close",
			"is_on_time",
		],
	},
]

# ---------------------------------------------------------------- chart ----
CHART_CONFIG = {
	"filters": {"filters": [], "logical_operator": "And"},
	"limit": 100,
	"order_by": [],
	"sparkline": False,
	"number_columns": [
		{
			"id": "orders",
			"measure_name": "Orders",
			"column_name": "name",
			"aggregation": "count",
			"data_type": "Integer",
		},
		{
			"id": "closed",
			"measure_name": "Closed",
			"expression": {"type": "expression", "expression": "count_if(is_closed == 1)"},
			"data_type": "Integer",
		},
		{
			"id": "open",
			"measure_name": "Open / Not Billed",
			"expression": {"type": "expression", "expression": "count_if(is_open == 1)"},
			"data_type": "Integer",
		},
		{
			"id": "ontime",
			"measure_name": "On-time Delivery",
			"expression": {
				"type": "expression",
				"expression": (
					"count_if(is_on_time == 1) / count_if((is_closed == 1) & (has_artwork == 1))"
				),
			},
			"data_type": "Decimal",
			"format": "percent",
		},
	],
	"number_column_options": [
		{"decimals": 0, "shorten": False},
		{"decimals": 0, "shorten": False},
		{"decimals": 0, "shorten": False},
		{"decimals": 1, "shorten": False},
	],
}

DASHBOARD_ITEMS = [
	{
		"type": "chart",
		"chart": CHART,
		"layout": {"x": 0, "y": 0, "w": 20, "h": 5, "i": "chart-portal-order-status-6m"},
		"layouts": {"sm": {"x": 0, "y": 0, "w": 20, "h": 5}},
	}
]


def upsert(doctype, name, fields):
	"""Create or update a document."""
	if frappe.db.exists(doctype, name):
		doc = frappe.get_doc(doctype, name)
		for key, value in fields.items():
			doc.set(key, value)
		doc.save(ignore_permissions=True)
		action = "updated"
	else:
		doc = frappe.new_doc(doctype)
		for key, value in fields.items():
			doc.set(key, value)
		doc.name = name
		# Insights names these doctypes by hash; keep the readable name so the
		# chart can point at the query and the dashboard at the chart.
		doc.flags.name_set = True
		doc.insert(ignore_permissions=True)
		action = "created"

	frappe.db.commit()
	return doc, action


def get_workbook():
	"""The site's own Insights workbook, created on first use.

	Insights names workbooks itself (a running number), so we find ours by
	title rather than by name. An existing artifact wins over the title, so a
	duplicate workbook from an earlier experiment never steals the artifacts
	away from the workbook they already live in.
	"""
	for doctype in ("Insights Dashboard v3", "Insights Chart v3", "Insights Query v3"):
		existing = frappe.db.get_all(
			doctype, filters={"name": ["like", "portal-order-status-%"]}, pluck="workbook"
		)
		if existing and frappe.db.exists("Insights Workbook", existing[0]):
			return existing[0]

	existing = frappe.db.get_all(
		"Insights Workbook", filters={"title": WORKBOOK_TITLE, "is_standard": 0}, pluck="name"
	)
	if existing:
		return existing[0]

	doc = frappe.new_doc("Insights Workbook")
	doc.title = WORKBOOK_TITLE
	doc.insert(ignore_permissions=True)
	frappe.db.commit()
	return doc.name


def drop_duplicate_workbooks(keep):
	"""Remove workbooks left behind by an earlier run that share our title."""
	for name in frappe.db.get_all(
		"Insights Workbook", filters={"title": WORKBOOK_TITLE, "is_standard": 0}, pluck="name"
	):
		if name == keep:
			continue
		# only safe when nothing points at it
		used = (
			frappe.db.exists("Insights Query v3", {"workbook": name})
			or frappe.db.exists("Insights Chart v3", {"workbook": name})
			or frappe.db.exists("Insights Dashboard v3", {"workbook": name})
		)
		if used:
			print(f"workbook {name}: still in use, keeping it")
			continue
		frappe.delete_doc("Insights Workbook", name, force=True, ignore_permissions=True)
		print(f"workbook {name}: deleted (duplicate)")


def build(months=MONTHS):
	"""Create the portal dashboard on this site."""
	if not frappe.db.exists("DocType", "Insights Dashboard v3"):
		frappe.throw("Insights is not installed on this site")

	workbook = get_workbook()
	drop_duplicate_workbooks(workbook)

	operations = json.loads(json.dumps(OPERATIONS))
	for operation in operations:
		for filt in operation.get("filters", []) or []:
			expression = filt.get("expression")
			if expression and "date_sub(today()" in expression.get("expression", ""):
				expression["expression"] = (
					f"transaction_date.between(date_sub(today(), {months}, 'month'), today())"
				)

	query, action = upsert(
		"Insights Query v3",
		QUERY,
		{
			"title": f"Portal Order Status (last {months} months)",
			"operations": frappe.as_json(operations),
			"use_live_connection": 1,
			"is_builder_query": 1,
			"is_script_query": 0,
			"is_native_query": 0,
			"workbook": workbook,
		},
	)
	print(f"query {QUERY}: {action}")

	chart, action = upsert(
		"Insights Chart v3",
		CHART,
		{
			"title": f"Order Status (last {months} months)",
			"chart_type": "Number",
			"query": QUERY,
			"config": frappe.as_json(CHART_CONFIG),
			"workbook": workbook,
			"visibility": "Everyone",
			"run_as_owner": 0,
		},
	)
	print(f"chart {CHART}: {action}")

	dashboard, action = upsert(
		"Insights Dashboard v3",
		DASHBOARD,
		{
			"title": "Portal Order Status",
			"route": DASHBOARD,
			"items": frappe.as_json(DASHBOARD_ITEMS),
			"workbook": workbook,
			"visibility": "Everyone",
		},
	)
	print(f"dashboard {DASHBOARD}: {action}")

	frappe.db.commit()
	return {"workbook": workbook, "query": query.name, "chart": chart.name, "dashboard": dashboard.name}
