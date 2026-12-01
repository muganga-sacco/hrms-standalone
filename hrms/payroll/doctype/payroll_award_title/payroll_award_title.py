# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

from frappe.model.document import Document


class PayrollAwardTitle(Document):
	def validate(self):
		if self.title:
			self.title = self.title.strip().upper()
