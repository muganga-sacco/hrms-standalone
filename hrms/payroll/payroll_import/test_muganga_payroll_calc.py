# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

from datetime import date

from hrms.payroll.payroll_import.muganga_payroll_calc import (
	calculate_lumpsum,
	calculate_staff,
	calculate_variable,
	round_rwf,
	sacco_social_fund,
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


def test_acting_30_days_or_less_splits_the_month():
	# 1–9 March on his basic, 10–30 March on the acting basic. 21 days is not more than 30.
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
	assert basic == 540_000
	assert position is None


def test_acting_longer_than_30_days_uses_acting_basic():
	acting = {
		"position": "Branch Manager",
		"basic_salary": 600_000,
		"from_date": date(2026, 11, 1),
		"to_date": date(2026, 12, 15),
	}
	november, november_position = staff_basic_for_month(
		400_000, 2026, 11, date_of_joining=date(2020, 1, 1), acting=[acting]
	)
	december, _december_position = staff_basic_for_month(
		400_000, 2026, 12, date_of_joining=date(2020, 1, 1), acting=[acting]
	)
	assert november == 600_000
	assert november_position == "Branch Manager"
	assert december == 500_000


def test_acting_title_uses_the_real_position():
	assert position_paid_as("Ag. DIRECTOR OF IT") == "DIRECTOR OF IT"
	assert position_paid_as("Ag.DIRECTOR OF IT") == "DIRECTOR OF IT"
	assert position_paid_as("Acting Director of IT") == "Director of IT"
	assert position_paid_as("Director of IT") == "Director of IT"
