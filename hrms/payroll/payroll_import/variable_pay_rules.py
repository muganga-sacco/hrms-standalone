# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""Rules for generated variable pay. Types are data, not a fixed list."""

from __future__ import annotations

from datetime import date

from frappe.utils import flt, getdate

from hrms.payroll.payroll_import.muganga_payroll_calc import round_rwf

FORMULA_PERCENT = "Percent of gross salary"
FORMULA_FULL = "Full gross salary"
FORMULA_FIXED = "Fixed amount"
SERVICE_MORE_THAN = "More than"
SERVICE_AT_LEAST = "At least"


def staff_gross_salary(employee: dict) -> float:
	"""Same gross as staff payroll: basic + transport + ITC + ICT."""
	return flt(employee.get("payroll_basic_salary")) + flt(
		employee.get("payroll_transport_allowance")
	) + flt(employee.get("payroll_itc_allowance")) + flt(employee.get("payroll_ict_allowance"))


def completed_service_months(joining, on_date) -> int | None:
	if not joining or not on_date:
		return None
	joining = getdate(joining)
	on_date = getdate(on_date)
	if on_date < joining:
		return 0
	total = (on_date.year - joining.year) * 12 + (on_date.month - joining.month)
	if on_date.day < joining.day:
		total -= 1
	return max(total, 0)


def service_is_met(months_in_company: int | None, comparison: str, required_months: int) -> bool:
	required = int(required_months or 0)
	if required <= 0:
		return True
	if months_in_company is None:
		return False
	if (comparison or SERVICE_AT_LEAST) == SERVICE_MORE_THAN:
		return months_in_company > required
	return months_in_company >= required


def performance_is_met(score, use_performance: int, minimum: float) -> bool:
	if not int(use_performance or 0):
		return True
	return flt(score) >= flt(minimum)


def gross_bonus(formula: str, gross: float, performance_score, use_performance: int, fixed_percent, fixed_amount) -> int:
	formula = formula or FORMULA_PERCENT
	if formula == FORMULA_FULL:
		return round_rwf(gross)
	if formula == FORMULA_FIXED:
		return round_rwf(fixed_amount)
	percent = flt(performance_score) if int(use_performance or 0) else flt(fixed_percent)
	return round_rwf(flt(gross) * percent / 100)


def employee_qualifies(employee: dict, rule: dict, payroll_month: date) -> dict | None:
	"""Return the review figures when the employee meets the type, otherwise None."""
	months = completed_service_months(employee.get("date_of_joining"), payroll_month)
	if not service_is_met(months, rule.get("service_comparison"), int(rule.get("service_months") or 0)):
		return None
	score = employee.get("payroll_performance_score")
	if not performance_is_met(score, rule.get("use_performance_score"), rule.get("minimum_performance")):
		return None
	gross = staff_gross_salary(employee)
	formula = rule.get("formula") or FORMULA_PERCENT
	if formula != FORMULA_FIXED and gross <= 0:
		return None
	bonus = gross_bonus(
		formula,
		gross,
		score,
		rule.get("use_performance_score"),
		rule.get("fixed_percent"),
		rule.get("fixed_amount"),
	)
	if bonus <= 0:
		return None
	return {
		"months_in_company": months or 0,
		"performance_score": flt(score) if int(rule.get("use_performance_score") or 0) else 0,
		"gross_salary": round_rwf(gross),
		"gross_bonus": bonus,
	}
