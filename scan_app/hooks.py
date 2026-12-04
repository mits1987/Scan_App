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

# Customer portal "Order Status" page (Web Page: printen-status, route /Order_status).
# Kept as a fixture so every site gets the same page on `bench migrate`.
fixtures = [
    {
        "dt": "Web Page",
        "filters": [["name", "=", "printen-status"]],
    },
]
