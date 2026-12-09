# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""Desk permissions so HR / DAF / MD see Payroll workspace links and Staff Payroll Dashboard.

Run:
  bench --site mysite.local execute hrms.payroll.setup.ensure_payroll_dashboard_permissions.ensure_payroll_dashboard_permissions
"""

from __future__ import annotations

import json

import frappe

PAYROLL_DASHBOARD_ROLES = ("HR Manager", "HR User", "DAF", "MD")
HR_PAYROLL_ROLES = ("HR Manager", "HR User")
VIEW_ONLY_ROLES = frozenset({"DAF", "MD"})
PAYSLIP_REQUEST_ALL_FLAGS = {
	"read": 1,
	"create": 1,
	"write": 1,
	"print": 1,
	"email": 1,
	"export": 1,
	"report": 1,
	"share": 1,
}
PAYSLIP_SELF_SERVICE_DOCTYPES = ("Workspace", "Page", "Employee")
VIEWER_IMPORTED_PAYROLL_FLAGS = {
	"read": 1,
	"export": 1,
	"print": 1,
	"report": 1,
}

HR_IMPORT_DOCTYPES = ("Imported Payroll Record", "Payroll Excel Upload", "Payroll Award")
HR_IMPORT_PERM_FLAGS = (
	"create",
	"read",
	"write",
	"delete",
	"submit",
	"cancel",
	"export",
	"print",
	"report",
	"email",
	"share",
)

# Doctypes DAF/MD need read to show Payroll workspace links (not HR upload).
VIEWER_LINK_DOCTYPES = (
	"Page",
	"Workspace",
	"Report",
	"Company",
	"Imported Payroll Record",
	"Payslip Request",
	"Payroll Excel Upload",
)
PAYROLL_EXCEL_APPROVER_FLAGS = {
	"read": 1,
	"write": 1,
	"print": 1,
	"email": 1,
	"export": 1,
	"report": 1,
}
PAYROLL_EXCEL_PENDING_FILTER = json.dumps({"status": ["in", ["Pending DAF", "Pending MD"]]})


def _ensure_custom_docperm_flags(doctype: str, role: str, flags: dict[str, int]) -> bool:
	"""Ensure Custom DocPerm row exists with the given permission flags (permlevel 0)."""
	existing = frappe.db.get_value(
		"Custom DocPerm",
		{"parent": doctype, "role": role, "permlevel": 0},
		"name",
	)
	if existing:
		doc = frappe.get_doc("Custom DocPerm", existing)
		changed = False
		for key, val in flags.items():
			if int(doc.get(key) or 0) != val:
				doc.set(key, val)
				changed = True
		if changed:
			doc.save(ignore_permissions=True)
			return True
		return False

	payload = {
		"doctype": "Custom DocPerm",
		"parent": doctype,
		"parenttype": "DocType",
		"parentfield": "permissions",
		"role": role,
		"permlevel": 0,
	}
	payload.update(flags)
	frappe.get_doc(payload).insert(ignore_permissions=True)
	return True


def _ensure_hr_import_docperms() -> dict[str, list[str]]:
	flags = {key: 1 for key in HR_IMPORT_PERM_FLAGS}
	added: dict[str, list[str]] = {}
	for doctype in HR_IMPORT_DOCTYPES:
		for role in HR_PAYROLL_ROLES:
			if _ensure_custom_docperm_flags(doctype, role, flags):
				added.setdefault(doctype, []).append(role)
	return added


def _ensure_doctype_read(doctype: str, role: str) -> bool:
	if frappe.db.exists(
		"DocPerm",
		{"parent": doctype, "role": role, "permlevel": 0, "read": 1},
	):
		return False
	if frappe.db.exists(
		"Custom DocPerm",
		{"parent": doctype, "role": role, "permlevel": 0, "read": 1},
	):
		return False

	frappe.get_doc(
		{
			"doctype": "Custom DocPerm",
			"parent": doctype,
			"parenttype": "DocType",
			"parentfield": "permissions",
			"role": role,
			"permlevel": 0,
			"read": 1,
		}
	).insert(ignore_permissions=True)
	return True


def _ensure_report_role(report: str, role: str) -> bool:
	if frappe.db.exists("Has Role", {"parent": report, "parenttype": "Report", "role": role}):
		return False
	frappe.get_doc(
		{
			"doctype": "Has Role",
			"parent": report,
			"parenttype": "Report",
			"parentfield": "roles",
			"role": role,
		}
	).insert(ignore_permissions=True)
	return True


def _ensure_workspace_role(workspace: str, role: str) -> bool:
	if frappe.db.exists("Has Role", {"parent": workspace, "parenttype": "Workspace", "role": role}):
		return False
	doc = frappe.get_doc(
		{
			"doctype": "Has Role",
			"parent": workspace,
			"parenttype": "Workspace",
			"parentfield": "roles",
			"role": role,
		}
	)
	doc.db_insert()
	return True


def _payslip_self_service_roles() -> list[str]:
	"""Every enabled Role except Guest — no whitelist (Requester, *Employee*, etc. all included)."""
	return frappe.get_all(
		"Role",
		filters={"disabled": 0, "name": ["not in", ["Guest"]]},
		pluck="name",
		order_by="name",
	)


def _ensure_payslip_self_service_for_all_roles() -> dict[str, list[str]]:
	"""Grant Payslip Request + My Payslips workspace to every role on the site."""
	payslip_roles: list[str] = []
	workspace_roles: list[str] = []
	employee_read_roles: list[str] = []
	for role in _payslip_self_service_roles():
		if _ensure_custom_docperm_flags("Payslip Request", role, PAYSLIP_REQUEST_ALL_FLAGS):
			payslip_roles.append(role)
		for doctype in PAYSLIP_SELF_SERVICE_DOCTYPES:
			if _ensure_doctype_read(doctype, role):
				employee_read_roles.append(f"{doctype}:{role}")
		if _ensure_workspace_role("My Payslips", role):
			workspace_roles.append(role)
	return {
		"payslip_request_custom_docperm_added": payslip_roles,
		"self_service_doctype_read_added": employee_read_roles,
		"my_payslips_workspace_roles_added": workspace_roles,
	}


def _ensure_variable_and_my_payroll_pages() -> None:
	from pathlib import Path

	from frappe.modules.import_file import import_file_by_path

	base = Path(frappe.get_app_path("hrms")) / "payroll" / "page"
	for folder in ("variable_dashboard", "my_payroll"):
		path = base / folder / f"{folder}.json"
		if path.exists():
			import_file_by_path(str(path), force=True)

	for role in ("HR Manager", "HR User"):
		_ensure_page_role("variable-dashboard", role)
	for role in _payslip_self_service_roles():
		_ensure_page_role("my-payroll", role)
	_ensure_workspace_page_link("My Payslips", "My Payroll", "my-payroll")
	_place_variable_dashboard_in_payroll()


def _place_variable_dashboard_in_payroll() -> None:
	"""Show Variable Dashboard under Payroll & payslips, not Settings."""
	if not frappe.db.exists("Workspace", "Payroll"):
		return
	_ensure_workspace_page_link("Payroll", "Variable Dashboard", "variable-dashboard")
	workspace = frappe.get_doc("Workspace", "Payroll")
	content = frappe.parse_json(workspace.content) or []
	changed = False
	for block in content:
		if block.get("type") != "header":
			continue
		text = (block.get("data") or {}).get("text") or ""
		if "Imported payroll" in text:
			block["data"]["text"] = text.replace("Imported payroll &amp; payslips", "Payroll &amp; payslips").replace(
				"Imported payroll & payslips", "Payroll & payslips"
			)
			changed = True
	if changed:
		workspace.content = json.dumps(content)
		workspace.db_update()

	payslip_idx = frappe.db.get_value(
		"Workspace Link",
		{"parent": "Payroll", "label": "Payslip workflow", "type": "Card Break"},
		"idx",
	)
	link_name = frappe.db.get_value(
		"Workspace Link",
		{"parent": "Payroll", "link_to": "variable-dashboard"},
		"name",
	)
	if not payslip_idx or not link_name:
		return
	current_idx = frappe.db.get_value("Workspace Link", link_name, "idx")
	if current_idx and current_idx < payslip_idx:
		return
	frappe.db.sql(
		"""
		UPDATE `tabWorkspace Link`
		SET idx = idx + 1
		WHERE parent = 'Payroll' AND idx >= %s AND name != %s
		""",
		(payslip_idx, link_name),
	)
	frappe.db.set_value("Workspace Link", link_name, "idx", payslip_idx, update_modified=False)


PAYSLIP_PENDING_STATUSES = ("Pending HR", "Pending DAF", "Pending MD", "Pending")
PAYSLIP_PENDING_FILTER = json.dumps({"status": ["in", list(PAYSLIP_PENDING_STATUSES)]})


def _ensure_payslip_request_pending_badge() -> None:
	"""Workspace '0 Pending' counted status=Pending after statuses became Pending HR / Pending DAF."""
	if not frappe.db.table_exists("Workspace Shortcut"):
		return
	frappe.db.sql(
		"""
		UPDATE `tabWorkspace Shortcut`
		SET stats_filter = %s, format = '{} Pending'
		WHERE link_to = 'Payslip Request' AND type = 'DocType'
			AND IFNULL(doc_view, 'List') != 'New'
			AND IFNULL(format, '') LIKE '%%Pending%%'
		""",
		PAYSLIP_PENDING_FILTER,
	)
	frappe.db.sql(
		"""
		UPDATE `tabWorkspace Shortcut`
		SET stats_filter = %s, format = '{} Pending'
		WHERE parent = 'Payroll' AND label = 'Payslip Request' AND type = 'DocType'
		""",
		PAYSLIP_PENDING_FILTER,
	)
	_ensure_my_payslips_own_only()


MY_PAYSLIP_OWNER_FILTER = '{owner: ["=", frappe.session.user]}'
MY_PAYSLIP_PENDING_FILTER = (
	'{owner: ["=", frappe.session.user], status: ["in", '
	'["Pending HR", "Pending DAF", "Pending MD", "Pending"]]}'
)
MY_PAYSLIP_APPROVED_FILTER = '{owner: ["=", frappe.session.user], status: ["=", "Approved"]}'


def _ensure_my_payslips_own_only() -> None:
	"""My Payslips workspace must not mix an approver's own slips with everyone else's."""
	if frappe.db.table_exists("Workspace Shortcut"):
		frappe.db.sql(
			"""
			UPDATE `tabWorkspace Shortcut`
			SET stats_filter = %s, format = NULL
			WHERE parent = 'My Payslips' AND link_to = 'Payslip Request' AND type = 'DocType'
				AND IFNULL(doc_view, 'List') != 'New'
			""",
			MY_PAYSLIP_OWNER_FILTER,
		)
	if not frappe.db.table_exists("Workspace Quick List"):
		return
	frappe.db.sql(
		"""
		UPDATE `tabWorkspace Quick List`
		SET quick_list_filter = %s
		WHERE parent = 'My Payslips' AND label = 'Pending HR approval'
		""",
		MY_PAYSLIP_PENDING_FILTER,
	)
	frappe.db.sql(
		"""
		UPDATE `tabWorkspace Quick List`
		SET quick_list_filter = %s
		WHERE parent = 'My Payslips' AND label = 'Approved — download payslip'
		""",
		MY_PAYSLIP_APPROVED_FILTER,
	)
	frappe.db.sql(
		"""
		UPDATE `tabWorkspace Quick List`
		SET quick_list_filter = %s
		WHERE parent = 'My Payslips' AND label = 'All my requests'
		""",
		MY_PAYSLIP_OWNER_FILTER,
	)


def _import_payroll_workspace_from_app() -> None:
	"""Production often skips workspace JSON if the DB row is newer or missing."""
	from pathlib import Path

	from frappe.modules.import_file import import_file_by_path

	app = Path(frappe.get_app_path("hrms"))
	for rel in (
		"payroll/workspace/payroll/payroll.json",
		"payroll/page/staff_payroll_dashboard/staff_payroll_dashboard.json",
		"payroll/page/payroll_settings/payroll_settings.json",
		"payroll/page/variable_dashboard/variable_dashboard.json",
	):
		path = app / rel
		if path.exists():
			import_file_by_path(str(path), force=True)


def _ensure_hr_workspace_includes_payroll() -> None:
	"""HR page stays the original layout. Payroll sits under HR in the sidebar like Leaves."""
	if not frappe.db.exists("Workspace", "HR"):
		return
	_import_payroll_workspace_from_app()
	payroll_shortcut_links = (
		"staff-payroll-dashboard",
		"Payslip Request",
		"Payroll Excel Upload",
		"Payroll",
		"variable-dashboard",
		"Payroll Settings",
	)
	frappe.db.sql(
		"""
		DELETE FROM `tabWorkspace Shortcut`
		WHERE parent = 'HR' AND link_to IN %s
		""",
		(payroll_shortcut_links,),
	)
	frappe.db.sql(
		"""
		DELETE FROM `tabWorkspace Link`
		WHERE parent = 'HR' AND (
			link_to IN %s
			OR (type = 'Card Break' AND label = 'Payroll')
		)
		""",
		(payroll_shortcut_links,),
	)
	workspace = frappe.get_doc("Workspace", "HR")
	content = frappe.parse_json(workspace.content) or []
	cleaned = []
	changed = False
	skip_names = {
		"Staff Payroll Dashboard",
		"Payslip Request",
		"Payroll Excel approval",
		"Payroll",
		"Variable Dashboard",
	}
	for block in content:
		kind = block.get("type")
		data = block.get("data") or {}
		name = data.get("shortcut_name") or data.get("card_name")
		if kind in ("shortcut", "card") and name in skip_names:
			changed = True
			continue
		cleaned.append(block)
	if changed:
		workspace.content = json.dumps(cleaned)
		workspace.db_update()

	if frappe.db.exists("Workspace", "Payroll"):
		# Nested sidebar matches parent_page to the HR workspace *title*.
		# Module must be HR: users who blocked the Payroll module still see Leaves/HR,
		# but a Payroll-module workspace is dropped from the sidebar.
		hr_title = frappe.db.get_value("Workspace", "HR", "title") or "HR"
		frappe.db.set_value("Workspace", "Payroll", "parent_page", hr_title, update_modified=False)
		frappe.db.set_value("Workspace", "Payroll", "is_hidden", 0, update_modified=False)
		frappe.db.set_value("Workspace", "Payroll", "public", 1, update_modified=False)
		frappe.db.set_value("Workspace", "Payroll", "module", "HR", update_modified=False)
		frappe.db.sql(
			"DELETE FROM `tabHas Role` WHERE parenttype = 'Workspace' AND parent = 'Payroll'"
		)
	_ensure_hr_workspace_report_cards()
	_ensure_original_hr_visible_without_hr_user()
	if frappe.db.exists("Workspace", "Shift & Attendance"):
		frappe.db.set_value("Workspace", "Shift & Attendance", "is_hidden", 1, update_modified=False)


def _ensure_hr_workspace_report_cards() -> None:
	"""Original HR cards: Setup, Leaves, Attendance, Expense Claim — not mixed into Other Reports."""
	if not frappe.db.exists("Workspace", "HR"):
		return
	breaks = (
		("Setup", "Company", 4),
		("Leaves", "Leave Application", 2),
		("Attendance", "Attendance", 3),
		("Expense Claim", "Expense Claim", 2),
	)
	for label, first_link, link_count in breaks:
		if frappe.db.exists("Workspace Link", {"parent": "HR", "type": "Card Break", "label": label}):
			continue
		idx = frappe.db.get_value(
			"Workspace Link",
			{"parent": "HR", "type": "Link", "link_to": first_link},
			"idx",
		)
		if not idx:
			continue
		frappe.db.sql(
			"UPDATE `tabWorkspace Link` SET idx = idx + 1 WHERE parent = 'HR' AND idx >= %s",
			idx,
		)
		frappe.get_doc(
			{
				"doctype": "Workspace Link",
				"parent": "HR",
				"parenttype": "Workspace",
				"parentfield": "links",
				"idx": idx,
				"type": "Card Break",
				"label": label,
				"link_count": link_count,
				"hidden": 0,
				"onboard": 0,
			}
		).db_insert()
	frappe.db.set_value(
		"Workspace Link",
		{"parent": "HR", "type": "Card Break", "label": "Other Reports"},
		"link_count",
		4,
		update_modified=False,
	)


def _ensure_original_hr_visible_without_hr_user() -> None:
	"""Match production HR page for Requester / Employee, without granting HR User."""
	if frappe.db.exists("Workspace", "HR"):
		frappe.db.set_value("Workspace", "HR", "is_hidden", 0, update_modified=False)
		frappe.db.set_value("Workspace", "HR", "public", 1, update_modified=False)
		if not (frappe.db.get_value("Workspace", "HR", "module") or "").strip():
			frappe.db.set_value("Workspace", "HR", "module", "HR", update_modified=False)
		for role in (
			"Requester",
			"Employee",
			"Employee Self Service",
			"Sales User",
			"HR User",
			"HR Manager",
		):
			_ensure_workspace_role("HR", role)
	_unblock_hr_module_for_self_service_users()
	flags = {"read": 1, "write": 1, "create": 1, "print": 1, "email": 1, "report": 1, "select": 1}
	read_flags = {"read": 1, "select": 1, "print": 1, "report": 1}
	doctypes = (
		"Leave Application",
		"Compensatory Leave Request",
		"Attendance",
		"Attendance Request",
		"Employee Checkin",
		"Expense Claim",
		"Travel Request",
		"Employee",
		"Company",
		"Designation",
	)
	link_doctypes = (
		"Leave Type",
		"Department",
		"Holiday List",
		"Leave Period",
	)
	roles = ("Requester", "Employee", "Employee Self Service", "Sales User")
	for doctype in doctypes:
		if not frappe.db.exists("DocType", doctype):
			continue
		for role in roles:
			_ensure_custom_docperm_flags(doctype, role, flags)
	for doctype in link_doctypes:
		if not frappe.db.exists("DocType", doctype):
			continue
		for role in roles:
			_ensure_custom_docperm_flags(doctype, role, read_flags)
	for role in roles:
		_ensure_page_role("team-updates", role)


def _unblock_hr_module_for_self_service_users() -> None:
	"""HR workspace is hidden if module HR is blocked on the User."""
	users = frappe.db.sql(
		"""
		SELECT DISTINCT parent
		FROM `tabHas Role`
		WHERE parenttype = 'User'
			AND role IN ('Requester', 'Employee', 'Employee Self Service', 'Sales User')
		""",
		pluck=True,
	)
	if not users:
		return
	frappe.db.sql(
		"""
		DELETE FROM `tabBlock Module`
		WHERE parenttype = 'User' AND module = 'HR' AND parent IN %(users)s
		""",
		{"users": users},
	)


def _ensure_payroll_excel_approval_access() -> None:
	for role in VIEW_ONLY_ROLES:
		_ensure_custom_docperm_flags("Payroll Excel Upload", role, PAYROLL_EXCEL_APPROVER_FLAGS)
	if not frappe.db.exists("Workspace", "Payroll"):
		return
	_insert_workspace_child(
		"Workspace Shortcut",
		"Payroll",
		"shortcuts",
		{
			"type": "DocType",
			"label": "Payroll Excel approval",
			"link_to": "Payroll Excel Upload",
			"doc_view": "List",
			"color": "Blue",
			"stats_filter": PAYROLL_EXCEL_PENDING_FILTER,
			"format": "{} Pending",
		},
		"Payroll Excel Upload",
	)
	if frappe.db.table_exists("Workspace Shortcut"):
		frappe.db.sql(
			"""
			UPDATE `tabWorkspace Shortcut`
			SET stats_filter = %s, format = '{} Pending', label = 'Payroll Excel approval'
			WHERE parent = 'Payroll' AND link_to = 'Payroll Excel Upload' AND type = 'DocType'
			""",
			PAYROLL_EXCEL_PENDING_FILTER,
		)
	_insert_workspace_child(
		"Workspace Link",
		"Payroll",
		"links",
		{
			"type": "Link",
			"label": "Payroll Excel Upload",
			"link_type": "DocType",
			"link_to": "Payroll Excel Upload",
			"link_count": 0,
		},
		"Payroll Excel Upload",
	)
	_insert_workspace_child(
		"Workspace Link",
		"Payroll",
		"links",
		{
			"type": "Link",
			"label": "Variable Pay",
			"link_type": "DocType",
			"link_to": "Variable Pay",
			"link_count": 0,
		},
		"Variable Pay",
	)
	_insert_workspace_child(
		"Workspace Shortcut",
		"Payroll",
		"shortcuts",
		{
			"type": "DocType",
			"label": "Variable Pay",
			"link_to": "Variable Pay",
			"doc_view": "List",
			"color": "Orange",
		},
		"Variable Pay",
	)
	_insert_workspace_child(
		"Workspace Link",
		"Payroll",
		"links",
		{
			"type": "Link",
			"label": "Variable pay lines",
			"link_type": "DocType",
			"link_to": "Payroll Award",
			"link_count": 0,
		},
		"Payroll Award",
	)
	_insert_workspace_child(
		"Workspace Link",
		"Payroll",
		"links",
		{
			"type": "Link",
			"label": "Variable pay types",
			"link_type": "DocType",
			"link_to": "Variable Pay Type",
			"link_count": 0,
		},
		"Variable Pay Type",
	)


def _ensure_payroll_settings_link() -> None:
	if not frappe.db.exists("Workspace", "Payroll"):
		return
	_ensure_workspace_page_link("Payroll", "Payroll Settings", "payroll-settings")
	_insert_workspace_child(
		"Workspace Shortcut",
		"Payroll",
		"shortcuts",
		{
			"type": "DocType",
			"label": "Payroll Settings",
			"link_to": "Payroll Settings",
			"doc_view": "List",
			"color": "Grey",
		},
		"Payroll Settings",
	)
	_insert_workspace_child(
		"Workspace Link",
		"Payroll",
		"links",
		{
			"type": "Link",
			"label": "Payroll Settings",
			"link_type": "DocType",
			"link_to": "Payroll Settings",
			"link_count": 0,
		},
		"Payroll Settings",
	)


def _ensure_workspace_page_link(workspace: str, label: str, page: str) -> None:
	if not frappe.db.exists("Workspace", workspace):
		return
	_insert_workspace_child(
		"Workspace Link",
		workspace,
		"links",
		{"type": "Link", "label": label, "link_type": "Page", "link_to": page, "link_count": 0},
		page,
	)
	_insert_workspace_child(
		"Workspace Shortcut",
		workspace,
		"shortcuts",
		{"type": "Page", "label": label, "link_to": page},
		page,
	)


def _insert_workspace_child(doctype: str, workspace: str, parentfield: str, values: dict, page: str) -> None:
	if frappe.db.exists(doctype, {"parent": workspace, "link_to": page}):
		return
	idx = frappe.db.sql(
		f"SELECT COALESCE(MAX(idx), 0) + 1 FROM `tab{doctype}` WHERE parent=%s",
		workspace,
	)[0][0]
	doc = frappe.get_doc({"doctype": doctype, "parent": workspace, "parenttype": "Workspace", "parentfield": parentfield, "idx": idx, **values})
	doc.db_insert()


def _ensure_page_role(page: str, role: str) -> bool:
	if frappe.db.exists("Has Role", {"parent": page, "parenttype": "Page", "role": role}):
		return False
	frappe.get_doc(
		{
			"doctype": "Has Role",
			"parent": page,
			"parenttype": "Page",
			"parentfield": "roles",
			"role": role,
		}
	).insert(ignore_permissions=True)
	return True


@frappe.whitelist()
def ensure_payroll_dashboard_permissions() -> dict:
	doctype_read: dict[str, list[str]] = {}
	hr_import = _ensure_hr_import_docperms()
	report_roles: list[str] = []
	page_roles: list[str] = []

	for role in PAYROLL_DASHBOARD_ROLES:
		doctypes = VIEWER_LINK_DOCTYPES if role in VIEW_ONLY_ROLES else ("Company", "Page", "Workspace", "Report")
		for doctype in doctypes:
			if _ensure_doctype_read(doctype, role):
				doctype_read.setdefault(doctype, []).append(role)

	for role in PAYROLL_DASHBOARD_ROLES:
		if _ensure_page_role("staff-payroll-dashboard", role):
			page_roles.append(role)

	# for role in VIEW_ONLY_ROLES:
	# 	if _ensure_report_role("Imported Payroll Register", role):
	# 		report_roles.append(role)
	# 	if _ensure_custom_docperm_flags("Imported Payroll Record", role, VIEWER_IMPORTED_PAYROLL_FLAGS):
	# 		doctype_read.setdefault("Imported Payroll Record", []).append(role)

	payslip_self_service = _ensure_payslip_self_service_for_all_roles()
	_ensure_variable_and_my_payroll_pages()
	_ensure_payslip_request_pending_badge()
	_ensure_payroll_excel_approval_access()
	_ensure_payroll_settings_link()
	_ensure_hr_workspace_includes_payroll()
	_ensure_custom_docperm_flags("Payroll Settings", "HR Manager", {"read": 1, "write": 1, "print": 1, "email": 1})
	_ensure_custom_docperm_flags("Payroll Settings", "HR User", {"read": 1, "write": 1, "print": 1, "email": 1})
	_ensure_page_role("payroll-settings", "System Manager")
	_ensure_page_role("payroll-settings", "HR Manager")
	_ensure_page_role("payroll-settings", "HR User")

	for doctype in doctype_read:
		frappe.clear_cache(doctype=doctype)

	frappe.clear_cache()
	frappe.db.commit()
	return {
		"doctype_read_added": doctype_read,
		"hr_import_perms_updated": hr_import,
		"report_roles_added": report_roles,
		"page_roles_added": page_roles,
		"payslip_self_service": payslip_self_service,
	}
