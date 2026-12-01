# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate


class ActingApprover(Document):
	def validate(self):
		if self.principal_employee == self.acting_employee:
			frappe.throw(_("Acting person cannot be the same as the person who is away."))
		if not self.principal_user:
			self.principal_user = frappe.db.get_value("Employee", self.principal_employee, "user_id")
		if not self.acting_user:
			self.acting_user = frappe.db.get_value("Employee", self.acting_employee, "user_id")
		if not self.principal_user:
			frappe.throw(_("The person who is away must have a User linked on Employee."))
		if not self.acting_user:
			frappe.throw(_("The acting person must have a User linked on Employee."))
		if self.from_date and self.to_date and getdate(self.to_date) < getdate(self.from_date):
			frappe.throw(_("To date cannot be before From date."))
		if not (self.cover_hr or self.cover_daf or self.cover_md):
			frappe.throw(_("Tick at least one of HR, DAF, or MD."))
