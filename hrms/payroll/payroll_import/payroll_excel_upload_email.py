# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""Email DAF / MD / HR when a payroll Excel upload is waiting for approval."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import escape_html, get_url, get_url_to_form

from hrms.payroll.payroll_import.payslip_request_email import (
	_sender_email,
	deliver_to_approvers,
)


def notify_payroll_excel_approval(doc, audience: str) -> None:
	audience = (audience or "DAF").upper()
	_send(doc, audience)


def notify_payroll_excel_rejected(doc) -> None:
	_send(doc, "HR", kind="rejected")


def notify_payroll_excel_approved(doc) -> None:
	_send(doc, "HR", kind="approved")


def notify_generated_payroll(doc, audience: str, kind: str = "pending") -> None:
	"""Email the approver for a generated payroll sheet, or HR when it is decided."""
	audience = (audience or "DAF").upper()
	extra = []
	if kind != "pending" and doc.submitted_by:
		submitter = (frappe.db.get_value("User", doc.submitted_by, "email") or "").strip()
		if submitter:
			extra.append(submitter)
	_send_generated(doc, "HR" if kind != "pending" else audience, kind, extra)


def _send(doc, audience: str, kind: str = "pending") -> None:
	link = get_url_to_form("Payroll Excel Upload", doc.name)
	sheet = (doc.payroll_sheet_type or "Staff Payroll").strip()
	period = (doc.payroll_period_label or doc.payroll_month_name or doc.name or "").strip()
	if kind == "rejected":
		subject = _("Payroll Excel – Rejected")
		reason = (doc.rejection_reason or "").strip()
		reason_html = (
			f"<p>{_('Reason')}: {escape_html(reason)}</p>" if reason else ""
		)
		message = f"""
			<p>Dear {escape_html(audience)}</p>
			<p>{escape_html(sheet)} for {escape_html(period)} was rejected.</p>
			{reason_html}
			<p><a href="{escape_html(link)}">{_("Open payroll Excel upload")}</a></p>
		"""
		header = [subject, "red"]
	elif kind == "approved":
		subject = _("Payroll Excel – Approved")
		message = f"""
			<p>Dear {escape_html(audience)}</p>
			<p>{escape_html(sheet)} for {escape_html(period)} has been approved by DAF and MD.</p>
			<p>Staff can now request payslips for this month.</p>
			<p><a href="{escape_html(link)}">{_("Open payroll Excel upload")}</a></p>
		"""
		header = [subject, "green"]
	else:
		subject = _("Payroll Excel – Approval Required")
		message = f"""
			<p>Dear {escape_html(audience)}</p>
			<p>HR has uploaded {escape_html(sheet)} for {escape_html(period)}.</p>
			<p>Kindly open the Excel and the signed payroll, confirm they match what you signed, and take the appropriate action.</p>
			<p><a href="{escape_html(link)}">{_("Open payroll Excel upload")}</a></p>
		"""
		header = [subject, "blue"]
	def send(recipients: list[str]) -> None:
		frappe.sendmail(
			recipients=recipients,
			subject=subject,
			message=message,
			sender=_sender_email(),
			now=True,
			expose_recipients="header",
			header=header,
		)

	deliver_to_approvers(audience, send)


def _send_generated(doc, audience: str, kind: str = "pending", extra_user_emails: list[str] | None = None) -> None:
	link = get_url("/app/staff-payroll-dashboard")
	sheet = (doc.payroll_sheet_type or "Staff Payroll").strip()
	period = ""
	month = getattr(doc, "payroll_month", None)
	if month:
		from frappe.utils import formatdate

		period = formatdate(month, "MMMM yyyy")
	if kind == "rejected":
		subject = _("Payroll – Rejected")
		reason = (doc.rejection_reason or "").strip()
		reason_html = f"<p>{_('Reason')}: {escape_html(reason)}</p>" if reason else ""
		message = f"""
			<p>Dear {escape_html(audience)}</p>
			<p>{escape_html(sheet)} for {escape_html(period)} was rejected.</p>
			{reason_html}
			<p><a href="{escape_html(link)}">{_("Open payroll")}</a></p>
		"""
		header = [subject, "red"]
	elif kind == "approved":
		subject = _("Payroll – Approved")
		message = f"""
			<p>Dear {escape_html(audience)}</p>
			<p>{escape_html(sheet)} for {escape_html(period)} has been approved by DAF and MD.</p>
			<p>Staff can now request payslips for this month.</p>
			<p><a href="{escape_html(link)}">{_("Open payroll")}</a></p>
		"""
		header = [subject, "green"]
	else:
		subject = _("Payroll – Approval Required")
		message = f"""
			<p>Dear {escape_html(audience)}</p>
			<p>{escape_html(sheet)} for {escape_html(period)} is waiting for your approval.</p>
			<p>Kindly review the sheet and take the appropriate action.</p>
			<p><a href="{escape_html(link)}">{_("Open payroll")}</a></p>
		"""
		header = [subject, "blue"]
	def send(recipients: list[str]) -> None:
		frappe.sendmail(
			recipients=recipients,
			subject=subject,
			message=message,
			sender=_sender_email(),
			now=True,
			expose_recipients="header",
			header=header,
		)

	deliver_to_approvers(audience, send, extra_user_emails)
