# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import frappe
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
