# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class GeneratedPayroll(Document):
	def validate(self):
		if not self.company or not self.payroll_month or not self.payroll_sheet_type:
			return
		existing = frappe.db.get_value(
			"Generated Payroll",
			{
				"company": self.company,
				"payroll_month": self.payroll_month,
				"payroll_sheet_type": self.payroll_sheet_type,
				"name": ["!=", self.name],
			},
			"name",
		)
		if existing:
			frappe.throw(
				_("Generated payroll for {0} {1} already exists.").format(
					self.payroll_sheet_type, self.payroll_month
				)
			)
