# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""HR-recorded acting approvers for HR, DAF, and MD while the main person is away."""

from __future__ import annotations

from calendar import monthrange
from datetime import date

import frappe
from frappe.utils import getdate


@frappe.whitelist()
def payroll_session_flags() -> dict:
	return {
		"acting": session_acting_flags(),
		"away": principal_away_flags(),
	}


def session_acting_flags(user: str | None = None) -> dict:
	user = user or frappe.session.user
	return {
		"hr": user_is_acting_for(user, "hr"),
		"daf": user_is_acting_for(user, "daf"),
		"md": user_is_acting_for(user, "md"),
	}


def user_is_acting_for(user: str | None, office: str) -> bool:
	user = user or frappe.session.user
	if not user or user == "Guest":
		return False
	field = {"hr": "cover_hr", "daf": "cover_daf", "md": "cover_md"}.get(office)
	if not field:
		return False
	for row in active_acting_rows(user):
		if row.get(field):
			return True
	return False


def user_is_acting_for_roles(user: str | None, roles: tuple[str, ...]) -> bool:
	wanted = set(roles)
	if {"HR User", "HR Manager"} & wanted:
		return user_is_acting_for(user, "hr")
	if "DAF" in wanted:
		return user_is_acting_for(user, "daf")
	if "MD" in wanted:
		return user_is_acting_for(user, "md")
	return False


def active_acting_rows(acting_user: str) -> list:
	if not frappe.db.exists("DocType", "Acting Approver"):
		return []
	today = getdate()
	rows = frappe.get_all(
		"Acting Approver",
		filters={"acting_user": acting_user, "enabled": 1},
		fields=[
			"name",
			"principal_user",
			"principal_employee",
			"acting_user",
			"from_date",
			"to_date",
			"cover_hr",
			"cover_daf",
			"cover_md",
		],
	)
	out = []
	for row in rows:
		if row.from_date and getdate(row.from_date) > today:
			continue
		if row.to_date and getdate(row.to_date) < today:
			continue
		out.append(row)
	return out


def user_already_approver(user: str | None = None) -> bool:
	"""True when this user already has HR, DAF, or MD, not only an acting appointment."""
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	if not user or user == "Guest":
		return False
	return bool({"HR Manager", "HR User", "DAF", "MD"} & set(frappe.get_roles(user)))


def principal_away_flags(user: str | None = None) -> dict:
	"""Offices this user cannot approve because someone is acting for them today."""
	user = user or frappe.session.user
	flags = {"hr": False, "daf": False, "md": False}
	if not user or user in ("Guest", "Administrator"):
		return flags
	if not frappe.db.exists("DocType", "Acting Approver"):
		return flags
	today = getdate()
	rows = frappe.get_all(
		"Acting Approver",
		filters={"principal_user": user, "enabled": 1},
		fields=["from_date", "to_date", "cover_hr", "cover_daf", "cover_md"],
	)
	for row in rows:
		if row.from_date and getdate(row.from_date) > today:
			continue
		if row.to_date and getdate(row.to_date) < today:
			continue
		if row.cover_hr:
			flags["hr"] = True
		if row.cover_daf:
			flags["daf"] = True
		if row.cover_md:
			flags["md"] = True
	return flags


def principal_is_away(user: str | None, office: str) -> bool:
	return bool(principal_away_flags(user).get(office))


def month_overlaps_period(month: date, start: date, end: date | None) -> bool:
	last = date(month.year, month.month, monthrange(month.year, month.month)[1])
	finish = end or date(9999, 12, 31)
	return last >= start and month <= finish


def request_within_acting_period(doc, user: str | None = None) -> bool:
	"""Every payroll month on the request falls inside an active acting appointment."""
	user = user or frappe.session.user
	if user_already_approver(user):
		return True
	rows = active_acting_rows(user)
	if not rows:
		return False
	from hrms.payroll.payroll_import.payroll_excel_approval import months_covered_by_payslip_request

	months = months_covered_by_payslip_request(doc)
	if not months:
		return False
	periods = [(getdate(row.from_date), getdate(row.to_date) if row.to_date else None) for row in rows]
	return all(
		any(month_overlaps_period(month, start, end) for start, end in periods if start)
		for month in months
	)


def acting_period_sql(user: str) -> str | None:
	"""Limit an acting-only approver to payslip requests inside the appointment."""
	if user_already_approver(user):
		return None
	rows = active_acting_rows(user)
	if not rows:
		return None
	parts = []
	for row in rows:
		if not row.from_date:
			continue
		start = frappe.db.escape(str(getdate(row.from_date)))
		end = frappe.db.escape(str(getdate(row.to_date)) if row.to_date else "9999-12-31")
		start_month = "COALESCE(`tabPayslip Request`.from_month, `tabPayslip Request`.payroll_month)"
		end_month = "COALESCE(`tabPayslip Request`.to_month, `tabPayslip Request`.from_month, `tabPayslip Request`.payroll_month)"
		parts.append(
			f"(LAST_DAY({start_month}) >= {start} AND {start_month} <= {end} "
			f"AND LAST_DAY({end_month}) >= {start} AND {end_month} <= {end})"
		)
	if not parts:
		return None
	return "(" + " OR ".join(parts) + ")"


def assert_may_decide_payslip(doc, office: str) -> None:
	user = frappe.session.user
	if user == "Administrator":
		return
	if principal_is_away(user, office):
		frappe.throw(
			_("You are away. The acting person approves during this period."),
			frappe.PermissionError,
		)
	if user_already_approver(user):
		return
	if user_is_acting_for(user, office) and request_within_acting_period(doc, user):
		return
	if user_is_acting_for(user, office):
		frappe.throw(
			_("This payslip is outside your acting period."),
			frappe.PermissionError,
		)
