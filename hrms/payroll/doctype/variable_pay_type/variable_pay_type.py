# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from hrms.payroll.payroll_import.variable_pay_rules import FORMULA_FIXED, FORMULA_PERCENT


class VariablePayType(Document):
	def validate(self):
		self.service_months = int(self.service_months or 0)
		if self.service_months < 0:
			frappe.throw(_("Months in the company cannot be negative."))
		seen = set()
		for row in self.months or []:
			if row.month in seen:
				frappe.throw(_("Month {0} is listed twice.").format(row.month))
			seen.add(row.month)
		if self.formula == FORMULA_PERCENT and self.use_performance_score:
			score = flt(self.minimum_performance)
			if score < 0 or score > 100:
				frappe.throw(_("Minimum performance score must be from 0 to 100."))
		if self.formula == FORMULA_PERCENT and not self.use_performance_score and flt(self.fixed_percent) <= 0:
			frappe.throw(_("Set the percent of gross salary."))
		if self.formula == FORMULA_FIXED and flt(self.fixed_amount) <= 0:
			frappe.throw(_("Set the fixed gross bonus."))
