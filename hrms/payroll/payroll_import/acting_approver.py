# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""HR-recorded acting approvers for HR, DAF, and MD while the main person is away."""

from __future__ import annotations

import frappe
from frappe.utils import getdate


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
