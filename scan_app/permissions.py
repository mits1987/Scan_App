"""Row-level scoping for customer portal accounts.

Frappe applies a User Permission only to the accounts that hold one. A Customer
portal account with **no** User Permission on Customer therefore used to read
*every* Sales Order on the site - `frappe.get_list` had nothing to narrow the
rows with, so the Customer role's plain "read" on Sales Order was enough.

This closes that gap at the permission layer, through Frappe's own
`permission_query_conditions` hook, so it covers every list query on the
site at once:

* the customer portal pages (`/portal?doctype=Sales Order`, Invoices, Shipments)
* the "Order Status" page (`frappe.client.get_list`)
* the query Frappe Insights builds for a chart - Insights reads Sales Order
  through `frappe.get_list`, so the same condition lands in its SQL

An account that is linked to no Customer sees nothing at all, rather than
everything.
"""

import frappe
from frappe.query_builder.utils import DocType

CUSTOMER_ROLE = "Customer"

# The doctypes a customer portal account reaches through the portal.
# Every one of them carries a `customer` Link field to the Customer doctype.
CUSTOMER_SCOPED_DOCTYPES = ("Sales Order", "Sales Invoice", "Delivery Note")

# Roles that mean "this account is staff", so the portal scoping does not
# apply to it. Internal staff read orders through their own role permissions
# and their own User Permissions.
STAFF_ROLES = ("System Manager",)

# Roles that carry no meaning of their own.
NON_ROLES = frozenset({"Guest", "All"})


def allowed_customer_names(user):
	"""The Customer records this account is scoped to.

	Empty means the account is not linked to any customer, and may therefore
	see no orders at all.
	"""
	if not user:
		return []

	return frappe.get_all(
		"User Permission",
		filters={"user": user, "allow": "Customer"},
		pluck="for_value",
	)


def is_portal_customer(user):
	"""Whether this account is a customer portal account rather than staff.

	A portal account is a Website User holding the Customer role. A system
	account whose only role is Customer counts as one too - it is a customer
	logged into the desk, not staff.
	"""
	if not user or user == "Administrator":
		return False

	roles = set(frappe.get_roles(user))

	if CUSTOMER_ROLE not in roles:
		return False

	if any(role in roles for role in STAFF_ROLES):
		return False

	if frappe.db.get_value("User", user, "user_type") == "Website User":
		return True

	return roles <= (NON_ROLES | {CUSTOMER_ROLE})


def customer_scope_condition(user=None, doctype=None):
	"""The WHERE clause that keeps a customer account inside its own orders.

	Registered through `permission_query_conditions`. Returns an empty string
	for anyone the scoping does not apply to, so staff and other roles are
	untouched.
	"""
	user = user or frappe.session.user

	if not is_portal_customer(user):
		return ""

	customers = allowed_customer_names(user)

	if not customers:
		# Linked to no Customer: an account with no scope may see no rows.
		# Returning everything here is the leak this closes.
		return "1 = 0"

	doctype = doctype or "Sales Order"
	if doctype not in CUSTOMER_SCOPED_DOCTYPES:
		return ""

	table = DocType(doctype)
	return table.customer.isin(customers)
