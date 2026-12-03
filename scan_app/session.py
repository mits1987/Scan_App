"""Session facts for the Scan App client.

This lives in its own module on purpose.  ``scan_app.api`` is imported by
every running worker the moment the app is used, so a change to it only
reaches the client after the workers restart - and the workers are shared
with the production site.  A module that has never been imported is loaded
from disk by the first request that needs it, so the endpoint below is
available the moment it is deployed, with no restart and no effect on the
other sites.
"""

import frappe
from frappe.utils import get_fullname


@frappe.whitelist()
def session_info():
	"""Return what the client needs to trust the page it is running.

	The scan page can come out of the service-worker cache after the phone
	signed in again, which leaves it holding the previous session's CSRF
	token and the previous user's name.  The client calls this to re-sync
	before it sends anything.

	It is a GET on purpose: Frappe only checks the CSRF token on unsafe
	methods, so this answers even when the page holds a token that the
	server no longer accepts.
	"""
	from frappe.sessions import get_csrf_token

	return {
		"csrf_token": get_csrf_token(),
		"user": frappe.session.user,
		"full_name": get_fullname(frappe.session.user),
	}
