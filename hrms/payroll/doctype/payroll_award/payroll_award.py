# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

PAYROLL_MONTHS = (
	"January",
	"February",
	"March",
	"April",
	"May",
	"June",
	"July",
	"August",
	"September",
	"October",
	"November",
	"December",
)


class PayrollAward(Document):
	def validate(self):
		today = getdate()
		if self.has_value_changed("payroll_month") and self.payroll_month:
			d = getdate(self.payroll_month)
			self.payroll_year = str(d.year)
			self.payroll_month_name = PAYROLL_MONTHS[d.month - 1]
			self.payroll_month = d.replace(day=1)
		else:
			if not self.payroll_year:
				self.payroll_year = str(today.year)
			if self.payroll_month_name not in PAYROLL_MONTHS:
				self.payroll_month_name = PAYROLL_MONTHS[today.month - 1]
			month_number = PAYROLL_MONTHS.index(self.payroll_month_name) + 1
			self.payroll_month = f"{self.payroll_year}-{month_number:02d}-01"
		if self.award_title and not self.remarks:
			self.remarks = self.award_title
		if self.employee and (not self.account_number or not self.beneficiary_bank):
			bank = frappe.db.get_value(
				"Employee",
				self.employee,
				["bank_ac_no", "bank_name"],
				as_dict=True,
			)
			if bank:
				if not self.account_number:
					self.account_number = bank.bank_ac_no
				if not self.beneficiary_bank:
					self.beneficiary_bank = bank.bank_name

	def on_submit(self):
		self._write_variable_sheet()

	def on_update_after_submit(self):
		before = self.get_doc_before_save()
		if before and before.payroll_month and self.payroll_month:
			old_month = getdate(before.payroll_month).replace(day=1)
			new_month = getdate(self.payroll_month).replace(day=1)
			if old_month != new_month:
				self._cancel_variable_record(before)
		if self.award_title:
			self.db_set("remarks", self.award_title, update_modified=False)
		self._write_variable_sheet()

	def _write_variable_sheet(self):
		from hrms.payroll.doctype.payroll_excel_upload.payroll_excel_upload import (
			_write_generated_sheet,
		)

		_write_generated_sheet(
			self.company,
			self.payroll_year,
			self.payroll_month_name,
			"Variable",
			employee=self.employee,
			source_award=self,
		)

	def on_cancel(self):
		self._cancel_variable_record(self)

	def _cancel_variable_record(self, source):
		from hrms.payroll.payroll_import.payroll_month_utils import normalize_employee_id_number

		month = getdate(source.payroll_month).replace(day=1)
		emp_id = normalize_employee_id_number(
			source.employee_number
			or frappe.db.get_value("Employee", source.employee, "employee_number")
		)
		name = frappe.db.exists(
			"Imported Payroll Record",
			{
				"employee_id_number": emp_id,
				"payroll_month": month,
				"payroll_sheet_type": "Variable",
				"docstatus": 1,
			},
		)
		if not name:
			return
		doc = frappe.get_doc("Imported Payroll Record", name)
		doc.flags.ignore_permissions = True
		if doc.docstatus == 1:
			doc.cancel()


@frappe.whitelist()
def get_award_groups():
	"""One row per payroll month and bonus type. The list opens the people inside it."""
	if not frappe.has_permission("Payroll Award", "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	rows = frappe.db.sql(
		"""
		SELECT
			payroll_month,
			award_type,
			MIN(award_title) AS award_title,
			COUNT(DISTINCT IFNULL(award_title, '')) AS title_count,
			COUNT(*) AS employees,
			SUM(docstatus = 1) AS submitted,
			SUM(docstatus = 0) AS draft
		FROM `tabPayroll Award`
		WHERE docstatus < 2
		GROUP BY payroll_month, award_type
		ORDER BY payroll_month DESC, award_type ASC
		""",
		as_dict=True,
	)
	for row in rows:
		month = getdate(row.payroll_month) if row.payroll_month else None
		row.month_label = month.strftime("%B %Y") if month else ""
		row.payroll_month = month.isoformat() if month else ""
		row.employees = int(row.employees or 0)
		row.submitted = int(row.submitted or 0)
		row.draft = int(row.draft or 0)
		row.title_count = int(row.title_count or 0)
		if row.title_count == 1 and row.award_title:
			row.label = row.award_title
		else:
			row.label = row.award_type
		if row.submitted == row.employees:
			row.status = "Submitted"
		elif row.draft == row.employees:
			row.status = "Draft"
		else:
			row.status = "Mixed"
	return rows
