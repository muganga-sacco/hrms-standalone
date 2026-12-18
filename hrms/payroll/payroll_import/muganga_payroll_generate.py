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
	pay_components_for_month,
	position_paid_as,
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
		paid = pay_components_for_month(
			{
				"basic": emp.get("payroll_basic_salary"),
				"transport": emp.get("payroll_transport_allowance"),
				"itc": emp.get("payroll_itc_allowance"),
				"ict": emp.get("payroll_ict_allowance"),
			},
			month.year,
			month.month,
			date_of_joining=emp.get("date_of_joining"),
			relieving_date=emp.get("relieving_date"),
			acting=_acting_appointments(emp.name),
		)
		basic = float(paid["basic"])
		if basic <= 0:
			continue
		if paid["position"]:
			emp["designation"] = paid["position"]
		package = {
			"basic_salary": basic,
			"transport_allowance": float(paid["transport"]),
			"itc_allowance": float(paid["itc"]),
			"ict_allowance": float(paid["ict"]),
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
		paid = pay_components_for_month(
			{"lumpsum": amount},
			month.year,
			month.month,
			date_of_joining=emp.get("date_of_joining"),
			relieving_date=emp.get("relieving_date"),
			acting=_acting_appointments(emp.name),
		)
		if float(paid["lumpsum"]) <= 0:
			continue
		if paid["position"]:
			emp["designation"] = paid["position"]
		calc = calculate_lumpsum(paid["lumpsum"])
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
		calc = calculate_variable(award.amount, emp.get("payroll_basic_salary"))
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
	if meta.has_field("relieving_date"):
		extra.append("relieving_date")
	fields = [
		"name",
		"employee_name",
		"employee_number",
		"date_of_joining",
		"relieving_date",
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


def _acting_appointments(employee: str) -> list[dict]:
	if not frappe.db.exists("DocType", "Employee Payroll Acting"):
		return []
	rows = frappe.get_all(
		"Employee Payroll Acting",
		filters={"parent": employee, "parenttype": "Employee"},
		fields=["position", "from_date", "to_date"],
	)
	for row in rows:
		package = acting_position_package(row.get("position"), employee)
		row["basic_salary"] = package.get("basic") or 0
		row["transport_allowance"] = package.get("transport") or 0
		row["itc_allowance"] = package.get("itc") or 0
		row["ict_allowance"] = package.get("ict") or 0
		row["lumpsum_amount"] = package.get("lumpsum") or 0
	return rows


def apply_acting_position_basics(doc, method=None):
	"""Fill each acting row from the real position before the form is shown or saved."""
	for row in doc.get("payroll_acting") or []:
		row.basic_salary = acting_position_basic(row.position, doc.name)


@frappe.whitelist()
def acting_position_basic(designation: str | None, employee: str | None = None) -> float:
	"""Basic of the real position. Ag. Director of IT uses Director of IT."""
	return float(acting_position_package(designation, employee).get("basic") or 0)


def acting_position_package(designation: str | None, employee: str | None = None) -> dict:
	"""Basic, allowances, and lumpsum of the real position."""
	if not designation:
		return {}
	paid_as = position_paid_as(designation)
	names = []
	if paid_as.lower() != designation.strip().lower():
		matched = _designation_named(paid_as)
		if matched:
			names.append(matched)
	names.append(designation)
	for name in names:
		package = _holder_package(name, employee)
		if package.get("basic"):
			return package
	return {}


def _designation_named(label: str) -> str | None:
	target = label.strip().lower()
	for name in frappe.get_all("Designation", pluck="name"):
		if (name or "").strip().lower() == target:
			return name
	return None


def _holder_package(designation: str, employee: str | None) -> dict:
	filters = {"status": "Active", "designation": designation}
	if employee:
		filters["name"] = ["!=", employee]
	rows = frappe.get_all(
		"Employee",
		filters=filters,
		fields=[
			"payroll_basic_salary",
			"payroll_transport_allowance",
			"payroll_itc_allowance",
			"payroll_ict_allowance",
			"payroll_lumpsum_amount",
			"receives_lumpsum",
		],
	)
	holders = [row for row in rows if float(row.payroll_basic_salary or 0) > 0]
	if not holders:
		return {}
	counts = {}
	for row in holders:
		amount = float(row.payroll_basic_salary)
		counts[amount] = counts.get(amount, 0) + 1
	basic = max(counts, key=lambda amount: (counts[amount], amount))
	holder = next(row for row in holders if float(row.payroll_basic_salary) == basic)
	lumpsum = float(holder.payroll_lumpsum_amount or 0) if int(holder.receives_lumpsum or 0) else 0
	return {
		"basic": basic,
		"transport": float(holder.payroll_transport_allowance or 0),
		"itc": float(holder.payroll_itc_allowance or 0),
		"ict": float(holder.payroll_ict_allowance or 0),
		"lumpsum": lumpsum,
	}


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
