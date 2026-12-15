# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

from __future__ import annotations

import frappe

from hrms.payroll.payroll_import.payroll_access import (
	HR_PAYROLL_ROLES,
	PAYROLL_DASHBOARD_VIEW_ROLES,
	user_can_request_own_payslip,
)


def extend_bootinfo(bootinfo) -> None:
	"""Send employees to My Payslips; payroll viewers keep HR app default."""
	from hrms.payroll.payroll_import.acting_approver import principal_away_flags, session_acting_flags
	from hrms.payroll.payroll_import.payroll_signoff import user_can_manage_cachet

	bootinfo["hrms_can_add_cachet"] = bool(user_can_manage_cachet())
	try:
		bootinfo["hrms_acting"] = session_acting_flags()
		bootinfo["hrms_away"] = principal_away_flags()
	except Exception:
		bootinfo["hrms_acting"] = {}
		bootinfo["hrms_away"] = {}
	if frappe.session.user in ("Guest", "Administrator"):
		return

	if not user_can_request_own_payslip():
		return
	roles = set(frappe.get_roles())
	if roles & (HR_PAYROLL_ROLES | PAYROLL_DASHBOARD_VIEW_ROLES | {"System Manager"}):
		return

	apps_data = bootinfo.get("apps_data") or {}
	apps_data["default_path"] = "/app/my-payslips"
	bootinfo["apps_data"] = apps_data
