# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

from datetime import date
from decimal import Decimal

from hrms.payroll.payroll_import.muganga_payroll_calc import (
	calculate_lumpsum,
	calculate_staff,
	calculate_variable,
	round_rwf,
	sacco_social_fund,
	pay_components_for_month,
	staff_basic_for_month,
	position_paid_as,
	staff_paye,
)


def test_sacco_social_fund_from_gross():
	assert round_rwf(sacco_social_fund(300_000)) == 1_000
	assert round_rwf(sacco_social_fund(301_000)) == 2_000
	assert round_rwf(sacco_social_fund(500_000)) == 2_000
	assert round_rwf(sacco_social_fund(501_000)) == 3_000
	assert round_rwf(sacco_social_fund(700_000)) == 3_000
	assert round_rwf(sacco_social_fund(701_000)) == 4_000
	assert round_rwf(sacco_social_fund(1_000_000)) == 4_000
	assert round_rwf(sacco_social_fund(1_000_001)) == 5_000


def test_staff_paye_matches_october_sample():
	assert round_rwf(staff_paye(1_200_000)) == 324_000
	assert round_rwf(staff_paye(450_000)) == 99_000
	assert round_rwf(staff_paye(560_000)) == 132_000


def test_staff_row_angelique_sample():
	out = calculate_staff(
		{
			"basic_salary": 1_000_000,
			"transport_allowance": 100_000,
			"itc_allowance": 50_000,
			"ict_allowance": 50_000,
			"has_brd_loan": True,
		}
	)
	assert round_rwf(out["gross_salary"]) == 1_200_000
	assert round_rwf(out["paye"]) == 324_000
	assert round_rwf(out["pension_employee"]) == 72_000
	assert round_rwf(out["oh_employer"]) == 22_000
	assert round_rwf(out["maternity_employee"]) == 3_300
	assert round_rwf(out["net_before_cbhi"]) == 800_700
	assert abs(out["cbhi"] - 4003.5) < 0.01
	assert abs(out["net_salary"] - 796696.5) < 0.01
	assert round_rwf(out["brd_loan"]) == 96_000
	assert round_rwf(out["muganga_sacco_social_fund"]) == 4_000
	assert abs(out["net_paid"] - 696696.5) < 0.01
	assert abs(out["compulsory_saving"] - 34834.825) < 0.01
	assert abs(out["take_home"] - 661861.675) < 0.01


def test_lumpsum_flat_paye_and_pension_only():
	out = calculate_lumpsum(350_000)
	assert round_rwf(out["paye"]) == 105_000
	assert round_rwf(out["pension_employee"]) == 21_000
	assert round_rwf(out["oh_employer"]) == 0
	assert round_rwf(out["cbhi"]) == 0
	assert round_rwf(out["net_salary"]) == 224_000


def test_variable_bonus_as_gross():
	out = calculate_variable(1_000_000, 800_000)
	assert round_rwf(out["basic_salary"]) == 800_000
	assert round_rwf(out["gross_salary"]) == 1_000_000
	assert round_rwf(out["paye"]) == 300_000
	assert round_rwf(out["pension_employee"]) == 60_000
	assert round_rwf(out["oh_employer"]) == 20_000
	assert round_rwf(out["maternity_employee"]) == 3_000


def test_basic_full_month_and_mid_month_join():
	full, position = staff_basic_for_month(300_000, 2026, 3, date_of_joining=date(2020, 1, 1))
	assert full == 300_000
	assert position is None
	joined, _position = staff_basic_for_month(300_000, 2026, 3, date_of_joining=date(2026, 3, 16))
	assert joined == 150_000


def test_acting_30_days_or_less_stays_on_his_own_pay():
	# 10–30 March is 21 days. The acting amounts have not started.
	basic, position = staff_basic_for_month(
		400_000,
		2026,
		3,
		date_of_joining=date(2020, 1, 1),
		acting=[
			{
				"position": "Branch Manager",
				"basic_salary": 600_000,
				"from_date": date(2026, 3, 10),
				"to_date": date(2026, 3, 30),
			}
		],
	)
	assert basic == 400_000
	assert position is None


def test_acting_starts_on_day_31():
	# 11 Nov is day 1. November stays on his own basic. 11 Dec is day 31.
	acting = {
		"position": "Director of IT",
		"basic_salary": 1_500_000,
		"transport_allowance": 80_000,
		"itc_allowance": 40_000,
		"ict_allowance": 20_000,
		"lumpsum_amount": 300_000,
		"from_date": date(2026, 11, 11),
	}
	own = {
		"basic": 900_000,
		"transport": 60_000,
		"itc": 10_000,
		"ict": 0,
		"lumpsum": 100_000,
	}
	november = pay_components_for_month(own, 2026, 11, date_of_joining=date(2020, 1, 1), acting=[acting])
	december = pay_components_for_month(own, 2026, 12, date_of_joining=date(2020, 1, 1), acting=[acting])
	january = pay_components_for_month(own, 2027, 1, date_of_joining=date(2020, 1, 1), acting=[acting])
	assert november["basic"] == 900_000
	assert november["transport"] == 60_000
	assert november["lumpsum"] == 100_000
	assert november["position"] is None
	# 1–10 Dec own, 11–30 Dec acting.
	assert december["basic"] == 1_300_000
	assert december["transport"] == Decimal("73333.33")
	assert december["itc"] == 30_000
	assert december["ict"] == Decimal("13333.33")
	assert december["lumpsum"] == Decimal("233333.33")
	assert december["position"] is None
	assert january["basic"] == 1_500_000
	assert january["transport"] == 80_000
	assert january["lumpsum"] == 300_000
	assert january["position"] == "Ag. Director of IT"


def test_acting_thirty_pay_days_ignore_the_31st_calendar_day():
	# 10 Oct is pay day 1. October has 30 pay days, so day 30 is 9 Nov and day 31 is 10 Nov.
	acting = {
		"position": "Director of IT",
		"basic_salary": 1_500_000,
		"from_date": date(2026, 10, 10),
		"to_date": date(2026, 12, 31),
	}
	october, october_position = staff_basic_for_month(
		900_000, 2026, 10, date_of_joining=date(2026, 9, 10), acting=[acting]
	)
	november, november_position = staff_basic_for_month(
		900_000, 2026, 11, date_of_joining=date(2026, 9, 10), acting=[acting]
	)
	december, december_position = staff_basic_for_month(
		900_000, 2026, 12, date_of_joining=date(2026, 9, 10), acting=[acting]
	)
	assert october == 900_000
	assert october_position is None
	assert november == 1_320_000
	assert november_position is None
	assert december == 1_500_000
	assert december_position == "Ag. Director of IT"


def test_february_is_a_30_day_payroll_month():
	# 2026 is not a leap year. Pay days 29 and 30 are both 28 February.
	full, _position = staff_basic_for_month(300_000, 2026, 2, date_of_joining=date(2020, 1, 1))
	assert full == 300_000
	joined, _position = staff_basic_for_month(300_000, 2026, 2, date_of_joining=date(2026, 2, 15))
	assert joined == 160_000
	acting = {
		"position": "Director of IT",
		"basic_salary": 1_500_000,
		"from_date": date(2026, 2, 10),
	}
	february, february_position = staff_basic_for_month(
		900_000, 2026, 2, date_of_joining=date(2020, 1, 1), acting=[acting]
	)
	march, march_position = staff_basic_for_month(
		900_000, 2026, 3, date_of_joining=date(2020, 1, 1), acting=[acting]
	)
	assert february == 900_000
	assert february_position is None
	assert march == 1_320_000
	assert march_position is None


def test_days_worked_scale_allowances_and_lumpsum():
	# Joined 16 March: 15 pay days out of 30.
	paid = pay_components_for_month(
		{"basic": 300_000, "transport": 60_000, "itc": 30_000, "ict": 0, "lumpsum": 90_000},
		2026,
		3,
		date_of_joining=date(2026, 3, 16),
	)
	assert paid["basic"] == 150_000
	assert paid["transport"] == 30_000
	assert paid["itc"] == 15_000
	assert paid["lumpsum"] == 45_000


def test_acting_title_uses_the_real_position():
	assert position_paid_as("Ag. DIRECTOR OF IT") == "DIRECTOR OF IT"
	assert position_paid_as("Ag.DIRECTOR OF IT") == "DIRECTOR OF IT"
	assert position_paid_as("Acting Director of IT") == "Director of IT"
	assert position_paid_as("Director of IT") == "Director of IT"
	from hrms.payroll.payroll_import.muganga_payroll_calc import acting_sheet_title

	assert acting_sheet_title("Director of IT") == "Ag. Director of IT"
	assert acting_sheet_title("Ag. DIRECTOR OF IT") == "Ag. DIRECTOR OF IT"
