"""Send a customer away from the Desk instead of showing "Not Permitted".

Frappe's own Desk page (`frappe/www/desk.py`) refuses a Website User:

    elif frappe.session.data.user_type == "Website User":
        frappe.throw(_("You are not permitted to access this page."), frappe.PermissionError)

so `GET /desk` answers HTTP 403 with the "Not Permitted" page. That is the
error a customer sees on their first login, and it happens because of a
round trip through the Desk:

1. The browser asks for `/desk` (a bookmark, a link in an email, or the site
   root). Frappe answers a Guest with `301 -> /login?redirect-to=/desk`.
2. The customer signs in. `login.js` honours `redirect-to` (and
   `localStorage.last_visited`) in preference to the home page in the login
   response, so the browser goes back to `/desk`.
3. `/desk` now belongs to a Website User, so it answers 403 "You are not
   permitted to access this page."

The nginx log on prod holds three copies of that trail, all with the customer
account's 72-byte login response:

    04/Dec 12:17:19  login 200  ->  GET /desk 403
    06/Dec 12:51:48  login 200  ->  GET /desk 403
    08/Dec 05:36:47  login 200  ->  GET /desk 403

This hook turns that 403 into a redirect to the portal home, so a customer who
lands on `/desk` ends up on the page they can actually use. The Desk itself is
untouched: a staff user still gets the Desk, and the portal pages still work.

It is off by default and switched on per site, because the app directory is
shared by every site: add this to the site's site_config.json to turn it on

    "portal_desk_redirect": 1
"""

import frappe

# The per-site switch, read from the site's site_config.json.
DESK_REDIRECT_CONF = "portal_desk_redirect"

# Where a customer is sent instead of the Desk.
PORTAL_HOME = "/portal"


def desk_redirect_enabled():
	"""Is the Desk redirect switched on for this site?"""
	return bool(frappe.conf.get(DESK_REDIRECT_CONF))


def after_request(response, request):
	"""Turn the Desk's 403 for a customer into a redirect to the portal."""
	if not desk_redirect_enabled():
		return

	if not is_desk_path(request.path):
		return

	# Only the "you are not permitted" answer is ours to change. Anything else
	# on /desk (a staff user's Desk, a missing page) is left alone.
	if response.status_code != 403:
		return

	if not is_portal_user():
		return

	redirect_to_portal(response)


def is_desk_path(path):
	"""Is this a request for the Desk?"""
	path = path or ""
	return path == "/desk" or path.startswith("/desk/")


def is_portal_user():
	"""Is the signed-in user a customer (a Website User)?"""
	if frappe.session.user == "Guest":
		return False
	return getattr(frappe.session.data, "user_type", None) == "Website User"


def redirect_to_portal(response):
	"""Send the browser to the portal home instead of the 403 page."""
	response.status_code = 302
	response.headers["Location"] = PORTAL_HOME
	response.set_data(b"")
