# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""Employee package fields, lumpsum amount, and statutory rates on Payroll Settings."""

from __future__ import annotations

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def ensure_muganga_payroll_setup():
	create_custom_fields(
		{
			"Employee": _employee_fields(),
			"Payroll Settings": _settings_fields(),
		},
		update=True,
	)
	frappe.clear_cache(doctype="Employee")
	frappe.clear_cache(doctype="Payroll Settings")
	_seed_payroll_rates()
	_seed_payroll_logo()
	_seed_variable_pay_types()


def _employee_fields() -> list[dict]:
	return [
		{
			"fieldname": "muganga_staff_payroll_section",
			"label": "Staff payroll package",
			"fieldtype": "Section Break",
			"insert_after": "bank_ac_no",
			"collapsible": 0,
		},
		{
			"fieldname": "payroll_basic_salary",
			"label": "Basic salary",
			"fieldtype": "Currency",
			"insert_after": "muganga_staff_payroll_section",
		},
		{
			"fieldname": "payroll_transport_allowance",
			"label": "Transport allowance CRO",
			"fieldtype": "Currency",
			"insert_after": "payroll_basic_salary",
		},
		{
			"fieldname": "payroll_itc_allowance",
			"label": "ITC allowance",
			"fieldtype": "Currency",
			"insert_after": "payroll_transport_allowance",
		},
		{
			"fieldname": "payroll_ict_allowance",
			"label": "ICT allowance",
			"fieldtype": "Currency",
			"insert_after": "payroll_itc_allowance",
			"description": "",
		},
		{
			"fieldname": "payroll_staff_col",
			"fieldtype": "Column Break",
			"insert_after": "payroll_ict_allowance",
		},
		{
			"fieldname": "payroll_sport_subscription",
			"label": "Sport subscription",
			"fieldtype": "Currency",
			"insert_after": "payroll_staff_col",
		},
		{
			"fieldname": "payroll_insurance_sanlam",
			"label": "Insurance Sanlam",
			"fieldtype": "Currency",
			"insert_after": "payroll_sport_subscription",
		},
		{
			"fieldname": "payroll_insurance_prime",
			"label": "Insurance Prime",
			"fieldtype": "Currency",
			"insert_after": "payroll_insurance_sanlam",
		},
		{
			"fieldname": "payroll_rpf",
			"label": "RPF",
			"fieldtype": "Currency",
			"insert_after": "payroll_insurance_prime",
			"description": "",
		},
		{
			"fieldname": "payroll_has_brd_loan",
			"label": "BRD Scholar loan (8% of gross)",
			"fieldtype": "Check",
			"insert_after": "payroll_rpf",
			"default": "0",
			"description": "",
		},
		{
			"fieldname": "payroll_compulsory_saving",
			"label": "Compulsory saving",
			"fieldtype": "Currency",
			"insert_after": "payroll_has_brd_loan",
			"hidden": 1,
			"read_only": 1,
			"description": "Auto: 5% of Net paid when payroll is generated.",
		},
		{
			"fieldname": "payroll_compulsory_saving_account",
			"label": "Compulsory saving account",
			"fieldtype": "Data",
			"insert_after": "payroll_compulsory_saving",
		},
		{
			"fieldname": "generate_employee_payroll",
			"label": "Generate payroll",
			"fieldtype": "Button",
			"insert_after": "payroll_compulsory_saving_account",
			"hidden": 1,
			"description": "",
		},
		{
			"fieldname": "muganga_loans_section",
			"label": "Open payroll loans",
			"fieldtype": "Section Break",
			"insert_after": "generate_employee_payroll",
			"collapsible": 1,
			"hidden": 1,
		},
		{
			"fieldname": "payroll_loans",
			"label": "Loans",
			"fieldtype": "Table",
			"options": "Employee Payroll Loan",
			"insert_after": "muganga_loans_section",
			"hidden": 1,
		},
		{
			"fieldname": "muganga_acting_section",
			"label": "Acting position",
			"fieldtype": "Section Break",
			"insert_after": "payroll_loans",
			"collapsible": 1,
		},
		{
			"fieldname": "payroll_acting",
			"label": "Acting",
			"fieldtype": "Table",
			"options": "Employee Payroll Acting",
			"insert_after": "muganga_acting_section",
			"description": "",
		},
		{
			"fieldname": "muganga_lumpsum_section",
			"label": "Lumpsum (monthly, this person only)",
			"fieldtype": "Section Break",
			"insert_after": "payroll_acting",
			"collapsible": 1,
		},
		{
			"fieldname": "receives_lumpsum",
			"label": "Include on lumpsum payroll",
			"fieldtype": "Check",
			"insert_after": "muganga_lumpsum_section",
			"default": "0",
		},
		{
			"fieldname": "payroll_lumpsum_amount",
			"label": "Monthly lumpsum amount",
			"fieldtype": "Currency",
			"insert_after": "receives_lumpsum",
			"depends_on": "receives_lumpsum",
			"description": "",
		},
		{
			"fieldname": "muganga_variable_pay_section",
			"label": "Variable pay",
			"fieldtype": "Section Break",
			"insert_after": "payroll_lumpsum_amount",
			"collapsible": 1,
		},
		{
			"fieldname": "payroll_performance_score",
			"label": "Performance score",
			"fieldtype": "Float",
			"insert_after": "muganga_variable_pay_section",
			"description": "",
		},
		{
			"fieldname": "muganga_signoff_section",
			"label": "Signature",
			"fieldtype": "Section Break",
			"insert_after": "payroll_performance_score",
			"collapsible": 1,
		},
		{
			"fieldname": "payroll_signature",
			"label": "Signature",
			"fieldtype": "Attach Image",
			"insert_after": "muganga_signoff_section",
			"description": "",
		},
		{
			"fieldname": "payroll_signatory_title",
			"label": "Signatory Title",
			"fieldtype": "Data",
			"insert_after": "payroll_signature",
			"description": "Title printed under the name on the payslip.",
		},
	]


def _settings_fields() -> list[dict]:
	return [
		{
			"fieldname": "muganga_statutory_section",
			"label": "Muganga statutory rates",
			"fieldtype": "Section Break",
			"insert_after": "md_payslip_notification_emails",
			"collapsible": 1,
			"description": "Percentages copied from the Staff / Lumpsum / Variable Excel files.",
		},
		{
			"fieldname": "payroll_logo",
			"label": "Payroll sheet logo",
			"fieldtype": "Attach Image",
			"insert_after": "muganga_statutory_section",
			"description": "Shown on generated payroll sheets and payslips. Not taken from Excel upload.",
		},
		{
			"fieldname": "muganga_pension_rate",
			"label": "Pension % (employee and employer)",
			"fieldtype": "Float",
			"insert_after": "payroll_logo",
			"default": "6",
		},
		{
			"fieldname": "muganga_oh_rate",
			"label": "OH employer %",
			"fieldtype": "Float",
			"insert_after": "muganga_pension_rate",
			"default": "2",
		},
		{
			"fieldname": "muganga_maternity_rate",
			"label": "Maternity % (employee and employer)",
			"fieldtype": "Float",
			"insert_after": "muganga_oh_rate",
			"default": "0.3",
		},
		{
			"fieldname": "muganga_cbhi_rate",
			"label": "CBHI % of net before CBHI",
			"fieldtype": "Float",
			"insert_after": "muganga_maternity_rate",
			"default": "0.5",
		},
		{
			"fieldname": "muganga_flat_paye_rate",
			"label": "Lumpsum and Variable PAYE %",
			"fieldtype": "Float",
			"insert_after": "muganga_cbhi_rate",
			"default": "30",
			"description": "Staff PAYE uses Rwanda bands. Lumpsum and Variable use this flat rate (30% on the sample files).",
		},
		{
			"fieldname": "muganga_brd_rate",
			"label": "BRD Scholar loan % of gross",
			"fieldtype": "Float",
			"insert_after": "muganga_flat_paye_rate",
			"default": "8",
			"description": "When BRD Scholar Loan is on the Employee, repayment is this percent of Gross Salary.",
		},
		{
			"fieldname": "muganga_compulsory_rate",
			"label": "Compulsory saving % of Net paid",
			"fieldtype": "Float",
			"insert_after": "muganga_brd_rate",
			"default": "5",
			"description": "Staff Excel: Compulsory Saving = Net paid × this rate.",
		},
	]


def _seed_payroll_rates() -> None:
	if not frappe.db.exists("DocType", "Payroll Settings"):
		return
	defaults = {
		"muganga_pension_rate": 6,
		"muganga_oh_rate": 2,
		"muganga_maternity_rate": 0.3,
		"muganga_cbhi_rate": 0.5,
		"muganga_flat_paye_rate": 30,
		"muganga_brd_rate": 8,
		"muganga_compulsory_rate": 5,
	}
	meta = frappe.get_meta("Payroll Settings")
	for field, value in defaults.items():
		if not meta.has_field(field):
			continue
		current = frappe.db.get_single_value("Payroll Settings", field)
		if current in (None, ""):
			frappe.db.set_single_value("Payroll Settings", field, value)
			continue
		try:
			if float(current) <= 0:
				frappe.db.set_single_value("Payroll Settings", field, value)
		except (TypeError, ValueError):
			frappe.db.set_single_value("Payroll Settings", field, value)


def _seed_payroll_logo() -> None:
	"""Keep the sheet logo on Payroll Settings / Company so it survives without Excel upload."""
	if not frappe.db.exists("DocType", "Payroll Settings"):
		return
	if not frappe.get_meta("Payroll Settings").has_field("payroll_logo"):
		return

	from hrms.payroll.payroll_import.payroll_sheet_layout import (
		_company_logo_file_url,
		_file_url_to_path,
		_latest_excel_sheet_logo,
		_logo_file_exists,
	)

	existing = frappe.db.get_single_value("Payroll Settings", "payroll_logo")
	if existing and _logo_file_exists(existing):
		_copy_logo_to_company(existing)
		return

	company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
	company_logo = _company_logo_file_url(company)
	source = company_logo if _logo_file_exists(company_logo) else _latest_excel_sheet_logo(company)
	if not source or not _logo_file_exists(source):
		return

	path = _file_url_to_path(source)
	if path:
		from frappe.utils.file_manager import save_file

		with open(path, "rb") as handle:
			content = handle.read()
		ext = path.rsplit(".", 1)[-1].lower() if "." in path else "png"
		file_doc = save_file(
			f"payroll-sheet-logo.{ext}",
			content,
			"Payroll Settings",
			"Payroll Settings",
			is_private=0,
			df="payroll_logo",
		)
		source = file_doc.file_url

	frappe.db.set_single_value("Payroll Settings", "payroll_logo", source)
	_copy_logo_to_company(source, company)


def _copy_logo_to_company(file_url: str, company: str | None = None) -> None:
	company = company or frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
	if not company:
		return
	meta = frappe.get_meta("Company")
	if not meta.has_field("company_logo"):
		return
	from hrms.payroll.payroll_import.payroll_sheet_layout import _logo_file_exists

	current = frappe.db.get_value("Company", company, "company_logo")
	if current and _logo_file_exists(current):
		return
	frappe.db.set_value("Company", company, "company_logo", file_url, update_modified=False)


def _seed_variable_pay_types() -> None:
	if not frappe.db.exists("DocType", "Variable Pay Type"):
		return
	specs = (
		{
			"type_name": "Performance Based Bonus",
			"formula": "Percent of gross salary",
			"service_comparison": "More than",
			"service_months": 6,
			"use_performance_score": 1,
			"minimum_performance": 70,
		},
		{
			"type_name": "Fidelity Bonus",
			"formula": "Full gross salary",
			"service_comparison": "At least",
			"service_months": 60,
			"use_performance_score": 0,
		},
	)
	for spec in specs:
		if frappe.db.exists("Variable Pay Type", spec["type_name"]):
			continue
		frappe.get_doc({"doctype": "Variable Pay Type", "active": 1, **spec}).insert(ignore_permissions=True)
	if frappe.db.table_exists("Workspace Shortcut"):
		frappe.db.sql(
			"""
			DELETE FROM `tabWorkspace Shortcut`
			WHERE parent = 'Payroll' AND link_to = 'Payroll Award'
			"""
		)
	if frappe.db.table_exists("Workspace Link"):
		frappe.db.sql(
			"""
			UPDATE `tabWorkspace Link`
			SET label = 'Variable pay lines'
			WHERE parent = 'Payroll' AND link_to = 'Payroll Award'
			  AND label IN ('Variable awards', 'Variable Pay')
			"""
		)
		frappe.db.sql(
			"""
			UPDATE `tabWorkspace Link`
			SET label = 'Variable titles'
			WHERE parent = 'Payroll' AND link_to = 'Payroll Award Title'
			  AND label IN ('Award titles', 'Payroll Award Title')
			"""
		)
