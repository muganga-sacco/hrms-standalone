# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""HR must set a salary password. DAF and MD may set one. Salary screens ask again after leaving."""

from __future__ import annotations

import hmac

import frappe
from frappe import _
from frappe.utils.password import get_decrypted_password, remove_encrypted_password, set_encrypted_password

SALARY_ROLES = {"HR Manager", "HR User", "DAF", "MD", "System Manager"}
PASSWORD_FIELD = "salary_access_password"
EMPLOYEE_SALARY_FIELDS = (
	"bank_ac_no",
	"payroll_basic_salary",
	"payroll_transport_allowance",
	"payroll_itc_allowance",
	"payroll_ict_allowance",
	"payroll_sport_subscription",
	"payroll_insurance_sanlam",
	"payroll_insurance_prime",
	"payroll_rpf",
	"payroll_has_brd_loan",
	"payroll_compulsory_saving",
	"payroll_compulsory_saving_account",
	"receives_lumpsum",
	"payroll_lumpsum_amount",
	"payroll_performance_score",
)


def salary_lock_applies(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if not user or user == "Guest":
		return False
	if user == "Administrator":
		return True
	if SALARY_ROLES & set(frappe.get_roles(user)):
		return True
	from hrms.payroll.payroll_import.acting_approver import session_acting_flags

	flags = session_acting_flags(user)
	return bool(flags.get("hr") or flags.get("daf") or flags.get("md"))


def salary_password_required(user: str | None = None) -> bool:
	"""HR must set the salary password. DAF and MD may set one, even if they also have an HR role."""
	user = user or frappe.session.user
	if not user or user == "Guest":
		return False
	roles = set(frappe.get_roles(user))
	if {"DAF", "MD"} & roles:
		return False
	from hrms.payroll.payroll_import.acting_approver import session_acting_flags

	flags = session_acting_flags(user)
	if flags.get("daf") or flags.get("md"):
		return False
	if {"HR Manager", "HR User"} & roles:
		return True
	return bool(flags.get("hr"))


def password_is_set(user: str | None = None) -> bool:
	user = user or frappe.session.user
	try:
		return bool(get_decrypted_password("User", user, PASSWORD_FIELD, raise_exception=False))
	except Exception:
		return False


def is_unlocked(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if not salary_lock_applies(user):
		return True
	if not password_is_set(user):
		return not salary_password_required(user)
	return bool(frappe.cache().get_value(_cache_key(user)))


def throw_if_salary_locked() -> None:
	if not salary_lock_applies():
		return
	if salary_password_required() and not password_is_set():
		frappe.throw(_("Set your salary access password before opening salary data."))
	if password_is_set() and not is_unlocked():
		frappe.throw(_("Enter your salary access password to open this data."), frappe.PermissionError)


def hide_employee_salary(doc, method=None) -> None:
	"""Blank payment fields on the form until this login has entered the salary password."""
	if not salary_lock_applies() or is_unlocked():
		return
	for fieldname in EMPLOYEE_SALARY_FIELDS:
		if doc.meta.has_field(fieldname):
			doc.set(fieldname, None)
	for row in doc.get("payroll_acting") or []:
		row.basic_salary = None
	doc.set_onload("salary_access_locked", 1)


def restore_employee_salary_if_locked(doc, method=None) -> None:
	"""A locked form must not wipe the saved salary when the employee is saved."""
	if not salary_lock_applies() or is_unlocked():
		return
	if doc.is_new():
		frappe.throw(_("Enter your salary access password before saving salary data."))
	if not frappe.db.exists("Employee", doc.name):
		return
	saved = frappe.db.get_value("Employee", doc.name, list(EMPLOYEE_SALARY_FIELDS), as_dict=True) or {}
	for fieldname in EMPLOYEE_SALARY_FIELDS:
		if doc.meta.has_field(fieldname):
			doc.set(fieldname, saved.get(fieldname))
	saved_acting = {
		row.name: row.basic_salary
		for row in frappe.get_all(
			"Employee Payroll Acting",
			filters={"parent": doc.name, "parenttype": "Employee"},
			fields=["name", "basic_salary"],
		)
	}
	for row in doc.get("payroll_acting") or []:
		if row.name in saved_acting:
			row.basic_salary = saved_acting[row.name]


@frappe.whitelist()
def salary_access_status() -> dict:
	applies = salary_lock_applies()
	return {
		"applies": applies,
		"required": salary_password_required() if applies else False,
		"password_set": password_is_set() if applies else False,
		"unlocked": is_unlocked(),
	}


@frappe.whitelist()
def set_salary_access_password(new_password: str, current_password: str | None = None) -> dict:
	user = frappe.session.user
	if not salary_lock_applies(user):
		frappe.throw(_("This password is only for users who can open salary data."), frappe.PermissionError)
	new_password = (new_password or "").strip()
	if len(new_password) < 6:
		frappe.throw(_("Use at least 6 characters."))
	if password_is_set(user):
		_check_password(user, current_password)
	set_encrypted_password("User", user, new_password, PASSWORD_FIELD)
	_mark_unlocked(user)
	return {"password_set": True, "unlocked": True}


@frappe.whitelist()
def unlock_salary_access(password: str) -> dict:
	user = frappe.session.user
	if not salary_lock_applies(user):
		return {"unlocked": True}
	if not password_is_set(user):
		if salary_password_required(user):
			frappe.throw(_("Set your salary access password first."))
		return {"unlocked": True}
	_check_password(user, password)
	_mark_unlocked(user)
	return {"unlocked": True}


@frappe.whitelist()
def lock_salary_access() -> dict:
	frappe.cache().delete_value(_cache_key(frappe.session.user))
	return {"unlocked": False}


@frappe.whitelist()
def clear_salary_access_password(user: str) -> dict:
	if "System Manager" not in frappe.get_roles() and frappe.session.user != "Administrator":
		frappe.throw(_("Only a System Manager can clear a salary access password."), frappe.PermissionError)
	if not user or not frappe.db.exists("User", user):
		frappe.throw(_("User is required."))
	remove_encrypted_password("User", user, PASSWORD_FIELD)
	frappe.cache().delete_value(_cache_key(user))
	return {"password_set": False}


def _check_password(user: str, password: str | None) -> None:
	stored = get_decrypted_password("User", user, PASSWORD_FIELD, raise_exception=False) or ""
	given = password or ""
	if not stored or len(stored) != len(given) or not hmac.compare_digest(stored, given):
		frappe.throw(_("Wrong salary access password."), frappe.AuthenticationError)


def _mark_unlocked(user: str) -> None:
	frappe.cache().set_value(_cache_key(user), 1, expires_in_sec=8 * 60 * 60)


def _cache_key(user: str) -> str:
	return f"salary_access_unlocked:{user}:{frappe.session.sid}"
