app_name = "scan_app"
app_title = "Scan App"
app_publisher = "Kreativ Gravures"
app_description = "One-screen barcode scanning PWA for Sales Order workflow updates"
app_email = "mits1987@gmail.com"
app_license = "mit"
app_version = "1.0.0"

# Nothing else is needed: the whole UI is a single www page at /scan.
# Deliberately NOT hooking into desk assets so the ERPNext UI stays untouched.

# Import modules so their @frappe.whitelist() endpoints are registered
import scan_app.session  # noqa: F401
import scan_app.api  # noqa: F401

# Customer portal row-level scoping. A customer portal account may only ever
# read the documents of the Customer it is linked to. Without this, a Customer
# account holding no User Permission on Customer reads every Sales Order on the
# site. See scan_app/permissions.py for why this lives at the permission layer.
permission_query_conditions = {
	"Sales Order": "scan_app.permissions.customer_scope_condition",
	"Sales Invoice": "scan_app.permissions.customer_scope_condition",
	"Delivery Note": "scan_app.permissions.customer_scope_condition",
}

# The customer portal home page. This app ships its own www/portal.html and
# www/portal.py, which shadow Frappe's own portal page: the home view is the
# last-30-days dashboard instead of "Welcome to the Portal", and the
# `?doctype=` list view is unchanged. Frappe resolves a page from the app that
# was installed last, so this app has to stay last in the installed apps for
# the shadow to hold. See scan_app/www/portal.py.

# The wide page layout for the customer portal. The hook gives every page of
# the portal the wide layout, not just the dashboard - the list pages and the
# Order Status page are rendered by Frappe's own templates, which this app
# does not control. See scan_app/portal_layout.py.
update_website_context = ["scan_app.portal_layout.update_website_context"]

# A customer who lands on /desk gets Frappe's "Not Permitted" 403, because the
# Desk refuses Website Users and the login page sends the customer back to
# /desk after signing in. This hook redirects that 403 to the portal home.
# Off by default; switch it on per site with "portal_desk_redirect": 1.
after_request = ["scan_app.portal_desk.after_request"]

# Customer portal "Order Status" page (Web Page: printen-status, route /Order_status).
# Kept as a fixture so every site gets the same page on `bench migrate`.
fixtures = [
    {
        "dt": "Web Page",
        "filters": [["name", "=", "printen-status"]],
    },
]
