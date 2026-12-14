# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

from datetime import date

from hrms.payroll.payroll_import.variable_pay_rules import (
	completed_service_months,
	employee_qualifies,
	gross_bonus,
	service_is_met,
)

PERFORMANCE = {
	"formula": "Percent of gross salary",
	"service_comparison": "More than",
	"service_months": 6,
	"use_performance_score": 1,
	"minimum_performance": 70,
}
FIDELITY = {
	"formula": "Full gross salary",
	"service_comparison": "At least",
	"service_months": 60,
	"use_performance_score": 0,
	"minimum_performance": 0,
}


def _employee(**overrides):
	row = {
		"date_of_joining": date(2020, 1, 1),
		"payroll_basic_salary": 400_000,
		"payroll_transport_allowance": 50_000,
		"payroll_itc_allowance": 30_000,
		"payroll_ict_allowance": 20_000,
		"payroll_performance_score": 80,
	}
	row.update(overrides)
	return row


def test_service_months_and_comparisons():
	assert completed_service_months(date(2026, 6, 1), date(2026, 12, 1)) == 6
	assert completed_service_months(date(2021, 8, 1), date(2026, 8, 1)) == 60
	assert service_is_met(6, "More than", 6) is False
	assert service_is_met(7, "More than", 6) is True
	assert service_is_met(60, "At least", 60) is True
	assert service_is_met(59, "At least", 60) is False


def test_performance_bonus_is_percent_of_basic():
	# Basic 400,000 and score 80 pays 320,000. Score 70 qualifies. Score 69 does not.
	paid = employee_qualifies(_employee(), PERFORMANCE, date(2026, 12, 1))
	assert paid["gross_salary"] == 400_000
	assert paid["gross_bonus"] == 320_000
	assert employee_qualifies(_employee(payroll_performance_score=70), PERFORMANCE, date(2026, 12, 1))[
		"gross_bonus"
	] == 280_000
	assert employee_qualifies(_employee(payroll_performance_score=69), PERFORMANCE, date(2026, 12, 1)) is None
	assert (
		employee_qualifies(
			_employee(date_of_joining=date(2026, 6, 1), payroll_performance_score=90),
			PERFORMANCE,
			date(2026, 12, 1),
		)
		is None
	)


def test_fidelity_bonus_is_full_basic_after_five_years():
	paid = employee_qualifies(
		_employee(date_of_joining=date(2021, 8, 1), payroll_performance_score=0),
		FIDELITY,
		date(2026, 8, 1),
	)
	assert paid["gross_bonus"] == 400_000
	assert paid["performance_score"] == 0
	scored = employee_qualifies(
		_employee(date_of_joining=date(2021, 8, 1), payroll_performance_score=10),
		FIDELITY,
		date(2026, 8, 1),
	)
	assert scored["gross_bonus"] == 400_000
	assert (
		employee_qualifies(
			_employee(date_of_joining=date(2021, 9, 1)),
			FIDELITY,
			date(2026, 8, 1),
		)
		is None
	)


def test_fixed_amount_type():
	assert gross_bonus("Fixed amount", 0, None, 0, 0, 25_000) == 25_000
