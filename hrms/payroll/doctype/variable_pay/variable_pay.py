# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from hrms.payroll.payroll_import.variable_pay_rules import employee_qualifies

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


class VariablePay(Document):
	def validate(self):
		self._set_payroll_month()
		self._check_type_month()
		self._check_duplicate()
		if self.docstatus == 0:
			self._fill_employees()
		for row in self.employees or []:
			if row.not_eligible and not (row.reason or "").strip():
				frappe.throw(_("Add a reason for {0}.").format(row.employee_name or row.employee))

	def on_submit(self):
		included = [row for row in self.employees or [] if not row.not_eligible]
		if not self.employees:
			frappe.throw(
				_("No employee meets {0} for {1}.").format(
					self.variable_pay_type, getdate(self.payroll_month).strftime("%B %Y")
				)
			)
		if not included:
			frappe.throw(_("Everyone on the list is marked not eligible."))
		title = _sheet_title(self.variable_pay_type, self.payroll_month)
		for row in included:
			if row.payroll_award and frappe.db.exists("Payroll Award", row.payroll_award):
				continue
			existing = _existing_award(row.employee, self.variable_pay_type, self.payroll_month)
			if existing:
				row.db_set("payroll_award", existing)
				continue
			award = frappe.get_doc(
				{
					"doctype": "Payroll Award",
					"employee": row.employee,
					"company": self.company,
					"payroll_year": self.payroll_year,
					"payroll_month_name": self.payroll_month_name,
					"payroll_month": self.payroll_month,
					"award_type": self.variable_pay_type,
					"amount": row.gross_bonus,
					"award_title": title,
				}
			)
			award.insert(ignore_permissions=True)
			award.submit()
			row.db_set("payroll_award", award.name)
		frappe.msgprint(
			_("Variable pay generated for {0}.").format(len(included)),
			indicator="green",
			alert=True,
		)

	def on_cancel(self):
		for row in self.employees or []:
			if not row.payroll_award:
				continue
			if frappe.db.get_value("Payroll Award", row.payroll_award, "docstatus") != 1:
				continue
			award = frappe.get_doc("Payroll Award", row.payroll_award)
			award.flags.ignore_permissions = True
			award.cancel()

	def _fill_employees(self, required=True):
		rule = frappe.get_doc("Variable Pay Type", self.variable_pay_type)
		if not rule.active:
			frappe.throw(_("{0} is not active.").format(rule.type_name))
		kept = {
			row.employee: (row.not_eligible, row.reason)
			for row in self.employees or []
			if row.not_eligible
		}
		self.employees = []
		for emp in _company_employees(self.company):
			figures = employee_qualifies(emp, rule.as_dict(), getdate(self.payroll_month))
			if not figures:
				continue
			excluded, reason = kept.get(emp.name, (0, None))
			self.append(
				"employees",
				{
					"employee": emp.name,
					"employee_name": emp.employee_name,
					"employee_number": emp.employee_number,
					"date_of_joining": emp.date_of_joining,
					"not_eligible": 1 if excluded else 0,
					"reason": reason if excluded else None,
					**figures,
				},
			)
		if required and not self.employees:
			frappe.throw(
				_("No employee meets {0} for {1}.").format(
					self.variable_pay_type, getdate(self.payroll_month).strftime("%B %Y")
				)
			)

	def _set_payroll_month(self):
		if self.payroll_month_name not in PAYROLL_MONTHS:
			frappe.throw(_("Select a month."))
		month_number = PAYROLL_MONTHS.index(self.payroll_month_name) + 1
		self.payroll_month = f"{self.payroll_year}-{month_number:02d}-01"

	def _check_type_month(self):
		months = frappe.get_all(
			"Variable Pay Type Month",
			filters={"parent": self.variable_pay_type, "parenttype": "Variable Pay Type"},
			pluck="month",
		)
		if months and self.payroll_month_name not in months:
			frappe.throw(
				_("{0} can be generated in {1}.").format(self.variable_pay_type, ", ".join(months))
			)

	def _check_duplicate(self):
		others = frappe.get_all(
			"Variable Pay",
			filters={
				"company": self.company,
				"variable_pay_type": self.variable_pay_type,
				"payroll_month": self.payroll_month,
				"docstatus": ["<", 2],
				"name": ["!=", self.name],
			},
			pluck="name",
		)
		if others:
			frappe.throw(
				_("{0} already exists for {1}.").format(others[0], self.variable_pay_type)
			)


@frappe.whitelist()
def preview_employees(company, variable_pay_type, payroll_year, payroll_month_name, kept=None):
	"""Return the qualifying employees for the form. Does not save."""
	if not frappe.has_permission("Variable Pay", "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	if isinstance(kept, str):
		kept = frappe.parse_json(kept)
	doc = frappe.new_doc("Variable Pay")
	doc.company = company
	doc.variable_pay_type = variable_pay_type
	doc.payroll_year = str(payroll_year)
	doc.payroll_month_name = payroll_month_name
	for row in kept or []:
		if int(row.get("not_eligible") or 0):
			doc.append(
				"employees",
				{
					"employee": row.get("employee"),
					"not_eligible": 1,
					"reason": row.get("reason"),
				},
			)
	doc._set_payroll_month()
	doc._check_type_month()
	doc._fill_employees(required=False)
	return [row.as_dict() for row in doc.employees]


def _company_employees(company: str) -> list[dict]:
	fields = [
		"name",
		"employee_name",
		"employee_number",
		"date_of_joining",
		"payroll_basic_salary",
		"payroll_transport_allowance",
		"payroll_itc_allowance",
		"payroll_ict_allowance",
	]
	if frappe.get_meta("Employee").has_field("payroll_performance_score"):
		fields.append("payroll_performance_score")
	return frappe.get_all(
		"Employee",
		filters={"status": "Active", "company": company},
		fields=fields,
	)


def _sheet_title(variable_pay_type: str, payroll_month) -> str:
	title = f"{variable_pay_type} {getdate(payroll_month).strftime('%B %Y')}".upper()
	if not frappe.db.exists("Payroll Award Title", title):
		frappe.get_doc(
			{
				"doctype": "Payroll Award Title",
				"title": title,
				"award_type": variable_pay_type,
			}
		).insert(ignore_permissions=True)
	return title


def _existing_award(employee: str, variable_pay_type: str, payroll_month) -> str | None:
	month = getdate(payroll_month).replace(day=1)
	rows = frappe.get_all(
		"Payroll Award",
		filters={"employee": employee, "award_type": variable_pay_type, "docstatus": 1},
		fields=["name", "payroll_month"],
	)
	for row in rows:
		if row.payroll_month and getdate(row.payroll_month).replace(day=1) == month:
			return row.name
	return None
