# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""Approval for payroll generated from Employee data, without a Payroll Excel Upload."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import now_datetime

from hrms.payroll.payroll_import.payroll_access import throw_if_not_hr_payroll
from hrms.payroll.payroll_import.payroll_month_utils import normalize_payroll_month

LOCKED_STATUSES = ("Pending DAF", "Pending MD", "Approved")
OPEN_STATUSES = ("Generated", "Rejected")


def generated_sheet_is_locked(company: str | None, payroll_month, sheet: str) -> bool:
	if not _doctype_ready():
		return False
	month = normalize_payroll_month(payroll_month)
	if not month or not company:
		return False
	status = frappe.db.get_value(
		"Generated Payroll",
		_key(company, month, sheet),
		"status",
	)
	return status in LOCKED_STATUSES


def reset_generated_approval(company: str | None, payroll_month, sheet: str) -> None:
	"""New generated rows are not approved until DAF and MD approve them again."""
	if not _doctype_ready() or not company:
		return
	month = normalize_payroll_month(payroll_month)
	if not month:
		return
	name = frappe.db.get_value("Generated Payroll", _key(company, month, sheet), "name")
	if name:
		doc = frappe.get_doc("Generated Payroll", name)
	else:
		doc = frappe.new_doc("Generated Payroll")
		doc.company = company
		doc.payroll_month = month
		doc.payroll_sheet_type = sheet
	doc.status = "Generated"
	doc.submitted_by = None
	doc.submitted_on = None
	doc.daf_approved_by = None
	doc.daf_approved_on = None
	doc.md_approved_by = None
	doc.md_approved_on = None
	doc.rejection_reason = None
	doc.flags.ignore_permissions = True
	doc.save()


def generated_approval_state(company: str | None, payroll_month, sheet: str) -> dict:
	if not company or not _doctype_ready():
		return {"applies": False}
	month = normalize_payroll_month(payroll_month)
	if not month:
		return {"applies": False}
	has_rows = _has_generated_rows(company, month, sheet)
	row = frappe.db.get_value(
		"Generated Payroll",
		_key(company, month, sheet),
		["name", "status", "rejection_reason", "submitted_by"],
		as_dict=True,
	)
	if not has_rows and not row:
		return {"applies": False}
	return {
		"applies": True,
		"name": row.name if row else None,
		"status": (row.status if row else None) or "Generated",
		"rejection_reason": (row.rejection_reason if row else None) or "",
		"submitted_by": row.submitted_by if row else None,
		"company": company,
		"payroll_month": month.isoformat(),
		"payroll_sheet_type": sheet,
	}


def generated_sheets_blocking_payslips(payroll_month) -> list[str]:
	"""Sheet types generated without an upload that are not yet Approved."""
	month = normalize_payroll_month(payroll_month)
	if not month or not _doctype_ready():
		return []
	rows = frappe.get_all(
		"Imported Payroll Record",
		filters={
			"payroll_month": month,
			"docstatus": 1,
			"payroll_excel_upload": ["is", "not set"],
		},
		fields=["company", "payroll_sheet_type"],
		limit_page_length=0,
	)
	blocking = []
	seen = set()
	for row in rows:
		sheet = row.payroll_sheet_type or "Staff Payroll"
		key = (row.company, sheet)
		if key in seen:
			continue
		seen.add(key)
		status = frappe.db.get_value(
			"Generated Payroll",
			_key(row.company, month, sheet),
			"status",
		)
		if status != "Approved":
			blocking.append(sheet)
	return blocking


def _has_generated_rows(company: str, month, sheet: str) -> bool:
	return bool(
		frappe.db.exists(
			"Imported Payroll Record",
			{
				"company": company,
				"payroll_month": month,
				"payroll_sheet_type": sheet,
				"docstatus": 1,
				"payroll_excel_upload": ["is", "not set"],
			},
		)
	)


def _key(company: str, month, sheet: str) -> dict:
	return {
		"company": company,
		"payroll_month": month,
		"payroll_sheet_type": sheet,
	}


def _doctype_ready() -> bool:
	return bool(frappe.db.exists("DocType", "Generated Payroll"))


def _load_for_action(company: str, payroll_month, payroll_sheet_type: str):
	month = normalize_payroll_month(payroll_month)
	sheet = (payroll_sheet_type or "Staff Payroll").strip()
	if not company or not month:
		frappe.throw(_("Company and payroll month are required."))
	if sheet not in ("Staff Payroll", "Lumpsum", "Variable"):
		frappe.throw(_("Select Staff Payroll, Lumpsum, or Variable."))
	if not _has_generated_rows(company, month, sheet):
		frappe.throw(_("Generate payroll for this month before sending it for approval."))
	name = frappe.db.get_value("Generated Payroll", _key(company, month, sheet), "name")
	if not name:
		reset_generated_approval(company, month, sheet)
		name = frappe.db.get_value("Generated Payroll", _key(company, month, sheet), "name")
	doc = frappe.get_doc("Generated Payroll", name)
	doc.flags.ignore_permissions = True
	return doc


@frappe.whitelist()
def submit_generated_payroll(company: str, payroll_month: str, payroll_sheet_type: str):
	throw_if_not_hr_payroll()
	doc = _load_for_action(company, payroll_month, payroll_sheet_type)
	if doc.status not in OPEN_STATUSES:
		frappe.throw(_("This generated payroll is already {0}.").format(doc.status))
	doc.status = "Pending DAF"
	doc.submitted_by = frappe.session.user
	doc.submitted_on = now_datetime()
	doc.rejection_reason = None
	doc.daf_approved_by = None
	doc.daf_approved_on = None
	doc.md_approved_by = None
	doc.md_approved_on = None
	doc.save()
	_notify_payroll_bell(
		doc,
		"daf",
		_("{0} for {1} is waiting for your approval.").format(doc.payroll_sheet_type, _period_label(doc)),
	)
	_notify_payroll_email(doc, "DAF", "pending")
	frappe.db.commit()
	return {"status": doc.status, "name": doc.name}


@frappe.whitelist()
def daf_approve_generated_payroll(company: str, payroll_month: str, payroll_sheet_type: str):
	from hrms.payroll.payroll_import.payroll_signoff import throw_if_not_daf

	throw_if_not_daf(_("Only DAF can approve this payroll."))
	doc = _load_for_action(company, payroll_month, payroll_sheet_type)
	if doc.status != "Pending DAF":
		frappe.throw(_("Only generated payroll waiting for DAF can be approved."))
	doc.daf_approved_by = frappe.session.user
	doc.daf_approved_on = now_datetime()
	doc.rejection_reason = None
	doc.status = "Pending MD"
	doc.save()
	_notify_payroll_bell(
		doc,
		"md",
		_("{0} for {1} is waiting for your approval.").format(doc.payroll_sheet_type, _period_label(doc)),
	)
	_notify_payroll_email(doc, "MD", "pending")
	frappe.db.commit()
	return {"status": doc.status, "name": doc.name}


@frappe.whitelist()
def md_approve_generated_payroll(company: str, payroll_month: str, payroll_sheet_type: str):
	from hrms.payroll.payroll_import.payroll_signoff import throw_if_not_md

	throw_if_not_md(_("Only MD can approve this payroll."))
	doc = _load_for_action(company, payroll_month, payroll_sheet_type)
	if doc.status != "Pending MD":
		frappe.throw(_("Only generated payroll waiting for MD can be approved."))
	doc.md_approved_by = frappe.session.user
	doc.md_approved_on = now_datetime()
	doc.rejection_reason = None
	doc.status = "Approved"
	doc.save()
	_notify_payroll_bell(
		doc,
		"submitter",
		_("{0} for {1} has been approved.").format(doc.payroll_sheet_type, _period_label(doc)),
	)
	_notify_payroll_email(doc, "HR", "approved")
	frappe.db.commit()
	return {"status": doc.status, "name": doc.name}


@frappe.whitelist()
def reject_generated_payroll(
	company: str,
	payroll_month: str,
	payroll_sheet_type: str,
	rejection_reason: str | None = None,
):
	from hrms.payroll.payroll_import.payroll_signoff import user_has_daf_access, user_has_md_access

	doc = _load_for_action(company, payroll_month, payroll_sheet_type)
	if doc.status == "Pending DAF" and not user_has_daf_access():
		frappe.throw(_("Only DAF can reject this payroll."), frappe.PermissionError)
	elif doc.status == "Pending MD" and not user_has_md_access():
		frappe.throw(_("Only MD can reject this payroll."), frappe.PermissionError)
	elif doc.status not in ("Pending DAF", "Pending MD"):
		frappe.throw(_("Only generated payroll waiting for approval can be rejected."))
	doc.status = "Rejected"
	doc.rejection_reason = (rejection_reason or "").strip() or _("Rejected")
	doc.save()
	_notify_payroll_bell(
		doc,
		"submitter",
		_("{0} for {1} was rejected. Reason: {2}").format(
			doc.payroll_sheet_type, _period_label(doc), doc.rejection_reason
		),
	)
	_notify_payroll_email(doc, "HR", "rejected")
	frappe.db.commit()
	return {"status": doc.status, "name": doc.name}


def _period_label(doc) -> str:
	month = normalize_payroll_month(doc.payroll_month)
	if not month:
		return doc.payroll_sheet_type or ""
	return month.strftime("%B %Y")


def _notify_payroll_email(doc, audience: str, kind: str) -> None:
	from hrms.payroll.payroll_import.payroll_excel_upload_email import notify_generated_payroll

	notify_generated_payroll(doc, audience, kind)


def _notify_payroll_bell(doc, audience: str, title: str) -> None:
	"""Bell alert for the approver whose turn it is, or for the person who sent the payroll."""
	if audience == "submitter":
		users = [doc.submitted_by] if doc.submitted_by else []
	else:
		users = _approver_users(audience)
	me = frappe.session.user
	for user in users:
		if not user or user in ("Guest", me):
			continue
		if not frappe.db.get_value("User", user, "enabled"):
			continue
		log = frappe.new_doc("Notification Log")
		log.for_user = user
		log.from_user = me
		log.type = "Alert"
		log.title = title
		log.document_type = "Generated Payroll"
		log.document_name = doc.name
		log.link = "/app/staff-payroll-dashboard"
		log.insert(ignore_permissions=True)


def _approver_users(office: str) -> list[str]:
	roles = {"daf": ("DAF",), "md": ("MD",), "hr": ("HR Manager", "HR User")}.get(office, ())
	users = set()
	for role in roles:
		users.update(
			frappe.get_all(
				"Has Role",
				filters={"role": role, "parenttype": "User"},
				pluck="parent",
			)
		)
	cover = {"daf": "cover_daf", "md": "cover_md", "hr": "cover_hr"}.get(office)
	if cover and frappe.db.exists("DocType", "Acting Approver"):
		from frappe.utils import getdate

		today = getdate()
		rows = frappe.get_all(
			"Acting Approver",
			filters={"enabled": 1, cover: 1},
			fields=["acting_user", "from_date", "to_date"],
		)
		for row in rows:
			if row.from_date and getdate(row.from_date) > today:
				continue
			if row.to_date and getdate(row.to_date) < today:
				continue
			if row.acting_user:
				users.add(row.acting_user)
	return list(users)
