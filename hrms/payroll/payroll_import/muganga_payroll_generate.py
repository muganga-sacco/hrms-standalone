# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""Build Imported Payroll Record rows from Employee package / lumpsum / variable awards."""

from __future__ import annotations

from datetime import date

import frappe
from frappe import _
from frappe.utils import getdate

from hrms.payroll.payroll_import.muganga_payroll_calc import (
	calculate_lumpsum,
	calculate_staff,
	calculate_variable,
)
from hrms.payroll.payroll_import.payroll_month_utils import (
	normalize_employee_id_number,
	normalize_payroll_month,
	payroll_period_label_for_month,
)

LOAN_FIELD = {
	"RPF": "rpf",
	"BRD Scholar Loan": "brd_loan",
}

SHEET_TITLES = {
	"Staff Payroll": "STAFF PAYROLL {label}",
	"Lumpsum": "LUMPSUM {label}",
	"Variable": "VARIABLE PAY {label}",
}


def generate_from_hr(upload_doc, employee: str | None = None, source_award=None) -> tuple[list[dict], str]:
	sheet = (upload_doc.payroll_sheet_type or "Staff Payroll").strip()
	month = normalize_payroll_month(upload_doc.payroll_month)
	if not month:
		frappe.throw(_("Set Year and Month before generating payroll."))
	if sheet == "Staff Payroll":
		rows = _staff_rows(upload_doc.company, month, employee=employee)
	elif sheet == "Lumpsum":
		rows = _lumpsum_rows(upload_doc.company, month, employee=employee)
	elif sheet == "Variable":
		rows = _variable_rows(
			upload_doc.company, month, employee=employee, source_award=source_award
		)
	else:
		frappe.throw(_("Select Staff Payroll, Lumpsum, or Variable."))

	label = payroll_period_label_for_month(month) or month.strftime("%B %Y")
	title = SHEET_TITLES[sheet].format(label=label.upper())
	for row in rows:
		row["payroll_month"] = month
		if not (sheet == "Variable" and (row.get("payroll_period_label") or "").strip()):
			row["payroll_period_label"] = title
	if sheet == "Variable" and rows:
		title = (rows[0].get("payroll_period_label") or title).strip()
	return rows, title


def _staff_rows(company: str, month: date, employee: str | None = None) -> list[dict]:
	employees = _company_employees(
		company,
		extra=[
			"payroll_basic_salary",
			"payroll_transport_allowance",
			"payroll_itc_allowance",
			"payroll_ict_allowance",
			"payroll_sport_subscription",
			"payroll_insurance_sanlam",
			"payroll_insurance_prime",
			"payroll_rpf",
			"payroll_has_brd_loan",
			"payroll_compulsory_saving_account",
		],
		employee=employee,
	)
	rows = []
	for emp in employees:
		basic = float(emp.get("payroll_basic_salary") or 0)
		if basic <= 0:
			continue
		package = {
			"basic_salary": basic,
			"transport_allowance": emp.get("payroll_transport_allowance"),
			"itc_allowance": emp.get("payroll_itc_allowance"),
			"ict_allowance": emp.get("payroll_ict_allowance"),
			"sport_subscription": emp.get("payroll_sport_subscription"),
			"insurance_sanlam": emp.get("payroll_insurance_sanlam"),
			"insurance_prime": emp.get("payroll_insurance_prime"),
			"rpf": emp.get("payroll_rpf"),
			"has_brd_loan": int(emp.get("payroll_has_brd_loan") or 0),
		}
		loans = _loans_for_month(emp.name, month)
		if loans.get("has_brd_loan"):
			package["has_brd_loan"] = True
		if loans.get("rpf"):
			package["rpf"] = float(package.get("rpf") or 0) + float(loans.get("rpf") or 0)
		package.update(
			{
				k: v
				for k, v in loans.items()
				if k not in ("rpf", "has_brd_loan", "muganga_sacco_social_fund")
			}
		)
		calc = calculate_staff(package)
		rows.append(_row_from_employee(emp, calc))
	if not rows:
		if employee:
			frappe.throw(_("This employee has no Basic salary on the Staff payroll package."))
		frappe.throw(_("No employees have a Basic salary on the Staff payroll package."))
	return rows


def _lumpsum_rows(company: str, month: date, employee: str | None = None) -> list[dict]:
	employees = _company_employees(
		company,
		extra=["receives_lumpsum", "payroll_lumpsum_amount"],
		employee=employee,
	)
	rows = []
	for emp in employees:
		if not int(emp.get("receives_lumpsum") or 0):
			continue
		amount = float(emp.get("payroll_lumpsum_amount") or 0)
		if amount <= 0:
			continue
		calc = calculate_lumpsum(amount)
		rows.append(_row_from_employee(emp, calc))
	if not rows:
		if employee:
			frappe.throw(_("Tick Include on lumpsum payroll and set Monthly lumpsum amount for this employee."))
		return []
	return rows


def _variable_rows(
	company: str, month: date, employee: str | None = None, source_award=None
) -> list[dict]:
	if not frappe.db.exists("DocType", "Payroll Award"):
		if employee:
			frappe.throw(_("No submitted Payroll Award for this employee in this month."))
		return []
	month_start = getdate(month).replace(day=1)
	awards = frappe.get_all(
		"Payroll Award",
		filters={"company": company, "docstatus": 1},
		fields=[
			"name",
			"employee",
			"employee_name",
			"employee_number",
			"amount",
			"remarks",
			"award_title",
			"award_type",
			"account_number",
			"beneficiary_bank",
			"payroll_month",
		],
	)
	awards = [
		row
		for row in awards
		if row.payroll_month and getdate(row.payroll_month).replace(day=1) == month_start
	]
	if employee:
		awards = [row for row in awards if row.employee == employee]
	if not awards and source_award and source_award.docstatus == 1:
		if (not employee or source_award.employee == employee) and source_award.payroll_month:
			if getdate(source_award.payroll_month).replace(day=1) == month_start:
				awards = [source_award]
	if not awards:
		if employee:
			frappe.throw(_("No submitted Payroll Award for this employee in this month."))
		return []
	rows = []
	for award in awards:
		emp = frappe.get_doc("Employee", award.employee)
		calc = calculate_variable(award.amount)
		row = _row_from_employee(
			{
				"name": emp.name,
				"employee_name": emp.employee_name,
				"employee_number": emp.employee_number or award.employee_number,
				"date_of_joining": emp.date_of_joining,
				"department": emp.department,
				"designation": emp.designation,
				"bank_name": award.beneficiary_bank or emp.bank_name,
				"bank_ac_no": award.account_number or emp.bank_ac_no,
				"payroll_compulsory_saving_account": None,
			},
			calc,
		)
		row["payroll_period_label"] = _variable_sheet_title(award, month)
		rows.append(row)
	return rows


def _variable_sheet_title(award, month: date) -> str:
	remarks = (award.get("remarks") or award.get("award_title") or "").strip()
	if remarks:
		return remarks.upper()
	kind = (award.get("award_type") or "Variable Pay").strip()
	label = month.strftime("%B %Y").upper()
	return f"{kind.upper()} {label}"


def _company_employees(company: str, extra: list[str], employee: str | None = None) -> list[dict]:
	meta = frappe.get_meta("Employee")
	extra = [name for name in extra if meta.has_field(name)]
	fields = [
		"name",
		"employee_name",
		"employee_number",
		"date_of_joining",
		"department",
		"designation",
		"bank_name",
		"bank_ac_no",
		"status",
		*extra,
	]
	filters = {"status": "Active"}
	if company:
		filters["company"] = company
	if employee:
		filters["name"] = employee
	return frappe.get_all("Employee", filters=filters, fields=fields)


def _loans_for_month(employee: str, month: date) -> dict:
	out = {
		"muganga_sacco_social_fund": 0.0,
		"rpf": 0.0,
		"brd_loan": 0.0,
		"has_brd_loan": False,
	}
	if not frappe.db.exists("DocType", "Employee Payroll Loan"):
		return out
	rows = frappe.get_all(
		"Employee Payroll Loan",
		filters={"parent": employee, "parenttype": "Employee"},
		fields=["loan_type", "amount", "from_month", "to_month"],
	)
	for row in rows:
		if row.from_month and getdate(row.from_month).replace(day=1) > month:
			continue
		if row.to_month and getdate(row.to_month).replace(day=1) < month:
			continue
		loan_type = (row.loan_type or "").strip()
		if "BRD" in loan_type.upper():
			out["has_brd_loan"] = True
			continue
		field = LOAN_FIELD.get(row.loan_type)
		if not field:
			continue
		out[field] = float(out[field]) + float(row.amount or 0)
	return out


def _row_from_employee(emp: dict, calc: dict) -> dict:
	employee_id = normalize_employee_id_number(emp.get("employee_number") or emp.get("name"))
	row = dict(calc)
	row.update(
		{
			"employee_id_number": employee_id,
			"employee_name": emp.get("employee_name"),
			"date_of_joining": emp.get("date_of_joining"),
			"department": emp.get("department"),
			"position": emp.get("designation"),
			"account_number": emp.get("bank_ac_no"),
			"bank": emp.get("bank_name"),
			"compulsory_saving_account": emp.get("payroll_compulsory_saving_account"),
		}
	)
	return row
