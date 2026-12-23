# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import flt, getdate

from hrms.payroll.payroll_import.payroll_access import (
	throw_if_not_hr_payroll,
	throw_if_not_payroll_dashboard_viewer,
	user_has_hr_payroll_access,
)
from hrms.payroll.payroll_import.payroll_employee_link import find_employee_for_payroll_id
from hrms.payroll.payroll_import.muganga_payroll_calc import round_rwf
from hrms.payroll.payroll_import.payroll_month_utils import normalize_payroll_month
from hrms.payroll.payroll_import.payroll_sheet_layout import (
	ensure_payroll_sheet_layout,
	get_payroll_excel_upload_for_month,
	get_payroll_sheet_footer,
	get_payroll_sheet_header,
	resolve_payroll_logo_file_url,
)

def _generated_approval(company, month, sheet: str) -> dict:
	from hrms.payroll.payroll_import.generated_payroll import generated_approval_state

	return generated_approval_state(company, month, sheet)


def _is_excel_total_row(record: dict) -> bool:
	"""Excel TOTAL LUMPSUM / GRAND TOTAL lines imported as fake staff double the footer."""
	blob = " ".join(
		str(record.get(key) or "")
		for key in ("employee_name", "employee_id_number", "department", "position")
	).upper()
	return "TOTAL LUMPSUM" in blob or blob.strip().startswith("GRAND TOTAL") or "GRAND TOTAL" in blob


LUMPSUM_NUMERIC_FIELDS = [
	"gross_salary",
	"paye",
	"pension_employee",
	"pension_employer",
	"net_salary",
]

VARIABLE_NUMERIC_FIELDS = [
	"basic_salary",
	"gross_salary",
	"paye",
	"pension_employee",
	"pension_employer",
	"oh_employer",
	"maternity_employee",
	"maternity_employer",
	"net_before_cbhi",
	"cbhi",
	"take_home",
]

NUMERIC_FIELDS = [
	"basic_salary",
	"transport_allowance",
	"itc_allowance",
	"ict_allowance",
	"gross_salary",
	"paye",
	"pension_employee",
	"pension_employer",
	"oh_employer",
	"maternity_employee",
	"maternity_employer",
	"net_before_cbhi",
	"cbhi",
	"net_salary",
	"muganga_sacco_social_fund",
	"rpf",
	"brd_loan",
	"sport_subscription",
	"insurance_sanlam",
	"insurance_prime",
	"net_paid",
	"compulsory_saving",
	"take_home",
]

@frappe.whitelist()
def get_payroll_dashboard_companies() -> list[str]:
	"""Companies for dashboard filter (no Company doctype read required on desk)."""
	throw_if_not_payroll_dashboard_viewer()
	companies = frappe.db.sql(
		"""
		SELECT DISTINCT company
		FROM `tabImported Payroll Record`
		WHERE docstatus = 1 AND company IS NOT NULL AND company != ''
		ORDER BY company ASC
		""",
		pluck=True,
	)
	companies = [c for c in companies if c]
	if not companies:
		default = frappe.db.get_single_value("Global Defaults", "default_company")
		if default:
			companies = [default]
	return companies


@frappe.whitelist()
def get_payroll_dashboard_options() -> dict:
	"""Company name plus the years that already have an uploaded payroll."""
	throw_if_not_payroll_dashboard_viewer()
	companies = get_payroll_dashboard_companies()
	latest = frappe.db.sql(
		"""
		SELECT MAX(payroll_month)
		FROM `tabImported Payroll Record`
		WHERE docstatus = 1 AND payroll_month IS NOT NULL
		"""
	)[0][0]
	years = frappe.db.sql(
		"""
		SELECT DISTINCT YEAR(payroll_month)
		FROM `tabImported Payroll Record`
		WHERE docstatus = 1 AND payroll_month IS NOT NULL
		""",
		pluck=True,
	)
	year_set = {int(year) for year in years if year}
	year_set.add(getdate().year)
	latest_iso = None
	if latest:
		latest_date = getdate(latest)
		latest_iso = latest_date.isoformat()
		year_set.add(latest_date.year)
	return {
		"companies": companies,
		"years": sorted(year_set, reverse=True),
		"latest_payroll_month": latest_iso,
	}


def _variable_sheet_heading(records: list[dict], month, company: str | None) -> str:
	"""Use Payroll Award remarks as the sheet title (not generic VARIABLE PAY)."""
	if frappe.db.exists("DocType", "Payroll Award"):
		filters = {"docstatus": 1, "payroll_month": month}
		if company:
			filters["company"] = company
		awards = frappe.get_all(
			"Payroll Award",
			filters=filters,
			fields=["remarks", "award_title", "award_type", "employee", "employee_number"],
		)
		employees = {str(r.get("employee") or "") for r in records}
		ids = {str(r.get("employee_id_number") or "").strip() for r in records}
		titles = []
		for award in awards:
			emp_ok = str(award.employee or "") in employees
			id_ok = str(award.employee_number or "").strip() in ids
			if not (emp_ok or id_ok):
				continue
			remarks = (award.remarks or award.award_title or "").strip()
			if remarks:
				titles.append(remarks.upper())
			elif award.award_type:
				titles.append(f"{award.award_type} {month.strftime('%B %Y')}".upper())
		if titles:
			return max(titles, key=len)
	label = (records[0].get("payroll_period_label") or "").strip()
	if label and not label.upper().startswith("VARIABLE PAY"):
		return label.upper()
	return f"VARIABLE PAY {month.strftime('%B %Y')}".upper()


def _variable_group_key(record: dict) -> str:
	upload = (record.get("payroll_excel_upload") or "").strip()
	if upload:
		return f"upload:{upload}"
	label = (record.get("payroll_period_label") or "").strip()
	return f"label:{label or 'Variable'}"


def _variable_month_response(records: list[dict], month, company: str | None, requested_month: str) -> dict:
	"""One sheet per bonus or incentive uploaded in the month."""
	groups: dict[str, list[dict]] = {}
	for record in records:
		groups.setdefault(_variable_group_key(record), []).append(record)

	sheets = []
	for group_records in groups.values():
		sheets.append(_one_variable_sheet(group_records, month, company))

	return {
		"layout": "variable",
		"generated_approval": _generated_approval(company, month, "Variable"),
		"signed_payrolls": _signed_payroll_files(company, month),
		"payroll_sheet_type": "Variable",
		"filters_applied": {
			"payroll_month": month.isoformat(),
			"payroll_sheet_type": "Variable",
			"company": company,
			"requested_payroll_month": normalize_payroll_month(requested_month).isoformat()
			if normalize_payroll_month(requested_month)
			else requested_month,
		},
		"payroll_month": month.isoformat(),
		"month_label": month.strftime("%B").upper(),
		"sheets": sheets,
		"rows": [],
		"count": sum(sheet["count"] for sheet in sheets),
	}


def _variable_packages(records: list[dict]) -> dict:
	"""Payroll basic salary and performance score for the employees on a variable sheet."""
	names = [record.get("employee") for record in records if record.get("employee")]
	if not names or not frappe.db.exists("DocType", "Employee"):
		return {}
	fields = ["name", "employee_number", "payroll_basic_salary"]
	if frappe.get_meta("Employee").has_field("payroll_performance_score"):
		fields.append("payroll_performance_score")
	rows = frappe.get_all("Employee", filters={"name": ["in", names]}, fields=fields)
	return {row.name: row for row in rows}


def _sheet_uses_bonus_score(title: str) -> bool:
	if not frappe.db.exists("DocType", "Variable Pay Type"):
		return "PERFORMANCE" in (title or "").upper()
	types = frappe.get_all(
		"Variable Pay Type",
		filters={"use_performance_score": 1},
		pluck="type_name",
	)
	heading = (title or "").upper()
	return any((name or "").upper() in heading for name in types)


def _one_variable_sheet(records: list[dict], month, company: str | None) -> dict:
	packages = _variable_packages(records)
	rows = []
	for idx, record in enumerate(records, start=1):
		staff_row = _staff_payroll_row_for_employee(record.get("employee_id_number"), month)
		row = {"sn": idx}
		for field in ROW_FIELDS:
			val = record.get(field)
			if staff_row:
				if field == "date_of_joining" and not val:
					val = staff_row.get("date_of_joining")
				elif field == "department" and staff_row.get("department"):
					val = staff_row.get("department")
				elif field == "position" and not val and staff_row.get("position"):
					val = staff_row.get("position")
			if field == "date_of_joining":
				val = val or _employee_date_of_joining(record)
			if field == "date_of_joining" and val:
				val = getdate(val).strftime("%d-%m-%Y")
			elif field in NUMERIC_FIELDS:
				val = round_rwf(val)
			row[field] = val
		package = packages.get(record.get("employee")) or {}
		if package:
			row["basic_salary"] = round_rwf(package.get("payroll_basic_salary"))
			row["performance_score"] = flt(package.get("payroll_performance_score"))
		bonus = flt(record.get("gross_bonus")) or flt(record.get("gross_salary"))
		row["gross_salary"] = round_rwf(bonus)
		if not flt(row.get("take_home")):
			row["take_home"] = round_rwf(record.get("net_salary"))
		rows.append(row)

	totals = {field: 0.0 for field in VARIABLE_NUMERIC_FIELDS}
	for row in rows:
		for field in VARIABLE_NUMERIC_FIELDS:
			totals[field] += flt(row.get(field))
	if not totals["take_home"]:
		totals["take_home"] = sum(flt(row.get("take_home")) for row in rows)

	title_label = _variable_sheet_heading(records, month, company)
	payroll_excel_upload = records[0].get("payroll_excel_upload")
	ensure_payroll_sheet_layout(payroll_excel_upload, allow_sync=False)
	header = get_payroll_sheet_header(
		company, title_label, payroll_excel_upload, payroll_sheet_type="Variable"
	)
	header["title"] = title_label
	footer = get_payroll_sheet_footer(
		company,
		payroll_month=month,
		payroll_excel_upload=payroll_excel_upload,
		payroll_sheet_type="Variable",
	)
	if not (footer.get("signatures") or []) and company:
		staff_upload = get_payroll_excel_upload_for_month(company, month, "Staff Payroll")
		if staff_upload and staff_upload != payroll_excel_upload:
			staff_footer = get_payroll_sheet_footer(
				company, payroll_month=month, payroll_excel_upload=staff_upload
			)
			if staff_footer.get("signatures"):
				footer = staff_footer
	if payroll_excel_upload and company and not header.get("logo_url"):
		staff_upload = get_payroll_excel_upload_for_month(company, month, "Staff Payroll")
		if staff_upload and staff_upload != payroll_excel_upload:
			header["logo_url"] = get_payroll_sheet_header(
				company, title_label, staff_upload, payroll_sheet_type="Variable"
			).get("logo_url")
			header["logo_missing"] = not bool(header.get("logo_url"))

	return {
		**header,
		"generated_approval": _generated_approval(company, month, "Variable"),
		"payroll_excel_upload": payroll_excel_upload,
		"payroll_period_label": title_label,
		"grand_total_label": f"GRAND TOTAL_{month.strftime('%B').upper()} {month.year}",
		"rows": rows,
		"totals": totals,
		"show_bonus_score": _sheet_uses_bonus_score(title_label),
		"count": len(rows),
		"footer": footer,
		"filters_applied": {
			"payroll_month": month.isoformat(),
			"payroll_sheet_type": "Variable",
			"company": company,
		},
	}


def _employee_date_of_joining(record: dict):
	employee = record.get("employee")
	if not employee:
		emp_id = (record.get("employee_id_number") or "").strip()
		if emp_id:
			employee = find_employee_for_payroll_id(emp_id)
	if not employee:
		return None
	return frappe.db.get_value("Employee", employee, "date_of_joining")


def _staff_payroll_row_for_employee(employee_id_number: str, payroll_month) -> dict | None:
	if not employee_id_number or not payroll_month:
		return None
	return frappe.db.get_value(
		"Imported Payroll Record",
		{
			"employee_id_number": employee_id_number,
			"payroll_month": payroll_month,
			"payroll_sheet_type": "Staff Payroll",
			"docstatus": 1,
		},
		["date_of_joining", "department", "position"],
		as_dict=True,
	)


def _lumpsum_sheet_banner(
	payroll_excel_upload: str | None, records: list[dict], fallback_label: str
) -> str:
	if payroll_excel_upload:
		upload_label = (frappe.db.get_value("Payroll Excel Upload", payroll_excel_upload, "payroll_period_label") or "").strip()
		if upload_label:
			return upload_label.upper()
	if records:
		labels = [(r.get("payroll_period_label") or "").strip() for r in records]
		best = max(labels, key=len, default="")
		if best and len(best) > len(fallback_label or ""):
			return best.upper()
	return (fallback_label or "").upper()


def _signed_payroll_files(company: str | None, month) -> list[dict]:
	"""Signed PDF or Excel attached to payroll uploads for this month."""
	filters: dict = {"payroll_month": month, "signed_payroll": ["is", "set"]}
	if company:
		filters["company"] = company
	rows = frappe.get_all(
		"Payroll Excel Upload",
		filters=filters,
		fields=["name", "payroll_sheet_type", "signed_payroll"],
		order_by="modified desc",
	)
	files = []
	for row in rows:
		file_url = row.signed_payroll
		file_name = frappe.db.get_value("File", {"file_url": file_url}, "file_name")
		if not file_name and file_url:
			file_name = file_url.rsplit("/", 1)[-1]
		files.append(
			{
				"upload": row.name,
				"payroll_sheet_type": row.payroll_sheet_type,
				"file_url": file_url,
				"file_name": file_name,
			}
		)
	return files


ROW_FIELDS = [
	"employee_id_number",
	"employee_name",
	"date_of_joining",
	"department",
	"position",
	*NUMERIC_FIELDS,
	"compulsory_saving_account",
	"account_number",
	"bank",
]


@frappe.whitelist()
def get_staff_payroll_dashboard(
	payroll_month: str,
	company: str | None = None,
	payroll_sheet_type: str | None = "Staff Payroll",
	payroll_excel_upload: str | None = None,
):
	if not payroll_month:
		frappe.throw(_("Payroll Month is required."))

	throw_if_not_payroll_dashboard_viewer()
	from hrms.payroll.payroll_import.salary_access import throw_if_salary_locked

	throw_if_salary_locked()

	month = normalize_payroll_month(payroll_month)
	if not month:
		frappe.throw(_("Payroll Month is required."))
	filters: dict = {"docstatus": 1, "payroll_month": month}
	if company:
		filters["company"] = company
	if payroll_excel_upload:
		filters["payroll_excel_upload"] = payroll_excel_upload
	effective_sheet_type = payroll_sheet_type if payroll_sheet_type not in ("All", "", None) else "Staff Payroll"
	if payroll_sheet_type and payroll_sheet_type not in ("All", ""):
		filters["payroll_sheet_type"] = payroll_sheet_type
	else:
		filters["payroll_sheet_type"] = ["in", ["Staff Payroll", "Lumpsum"]]

	records = frappe.get_all(
		"Imported Payroll Record",
		filters=filters,
		fields=ROW_FIELDS
		+ ["payroll_period_label", "currency", "payroll_excel_upload", "company", "employee"],
		order_by="payroll_period_label asc, employee_id_number asc",
	)
	records = [row for row in records if not _is_excel_total_row(row)]

	effective_company = company or (records[0].get("company") if records else None)
	if effective_sheet_type == "Variable":
		return _variable_month_response(records, month, effective_company, payroll_month)

	rows = []
	for idx, record in enumerate(records, start=1):
		staff_row = (
			_staff_payroll_row_for_employee(record.get("employee_id_number"), month)
			if effective_sheet_type in ("Lumpsum", "Variable")
			else None
		)
		row = {"sn": idx}
		for field in ROW_FIELDS:
			val = record.get(field)
			if staff_row:
				if field == "date_of_joining" and not val:
					val = staff_row.get("date_of_joining")
				elif field == "department" and staff_row.get("department"):
					val = staff_row.get("department")
				elif field == "position" and not val and staff_row.get("position"):
					val = staff_row.get("position")
			if field == "date_of_joining":
				val = val or _employee_date_of_joining(record)
			if field == "date_of_joining" and val:
				val = getdate(val).strftime("%d-%m-%Y")
			elif field in NUMERIC_FIELDS:
				val = round_rwf(val)
			row[field] = val
		if effective_sheet_type == "Variable" and not flt(row.get("take_home")):
			row["take_home"] = round_rwf(record.get("net_salary"))
		rows.append(row)

	if effective_sheet_type == "Lumpsum":
		total_fields = LUMPSUM_NUMERIC_FIELDS
	elif effective_sheet_type == "Variable":
		total_fields = VARIABLE_NUMERIC_FIELDS
	else:
		total_fields = NUMERIC_FIELDS
	if effective_sheet_type == "Staff Payroll":
		from hrms.payroll.payroll_import.muganga_payroll_calc import staff_amounts_from_net

		for row in rows:
			row.update(staff_amounts_from_net(row))

	totals = {field: 0.0 for field in total_fields}
	for row in rows:
		for field in total_fields:
			totals[field] += flt(row.get(field))

	title_label = month.strftime("%B %Y")
	if records:
		title_label = records[0].get("payroll_period_label") or title_label
	currency = records[0].get("currency") if records else None
	if not currency and effective_company:
		currency = frappe.db.get_value("Company", effective_company, "default_currency")

	payroll_excel_upload = (
		records[0].get("payroll_excel_upload")
		if records
		else get_payroll_excel_upload_for_month(effective_company, month, effective_sheet_type)
	)
	ensure_payroll_sheet_layout(payroll_excel_upload, allow_sync=False)
	header = get_payroll_sheet_header(
		effective_company, title_label, payroll_excel_upload, payroll_sheet_type=effective_sheet_type
	)
	if effective_sheet_type in ("Lumpsum", "Variable"):
		banner = _lumpsum_sheet_banner(payroll_excel_upload, records, title_label)
		if banner:
			header["title"] = banner
	elif records:
		period = (records[0].get("payroll_period_label") or "").strip()
		if period and "STAFF PAYROLL" in period.upper():
			header["title"] = period.upper()

	footer = get_payroll_sheet_footer(
		effective_company,
		payroll_month=month,
		payroll_excel_upload=payroll_excel_upload,
		payroll_sheet_type=effective_sheet_type,
	)
	if (
		effective_sheet_type == "Lumpsum"
		and footer.get("source") == "fallback"
		and not (footer.get("signatures") or [])
		and effective_company
	):
		staff_upload = get_payroll_excel_upload_for_month(effective_company, month, "Staff Payroll")
		if staff_upload and staff_upload != payroll_excel_upload:
			staff_footer = get_payroll_sheet_footer(
				effective_company,
				payroll_month=month,
				payroll_excel_upload=staff_upload,
			)
			if staff_footer.get("signatures"):
				footer = staff_footer

	if effective_sheet_type == "Lumpsum" and payroll_excel_upload:
		if not resolve_payroll_logo_file_url(effective_company, payroll_excel_upload) and effective_company:
			staff_upload = get_payroll_excel_upload_for_month(effective_company, month, "Staff Payroll")
			if staff_upload and staff_upload != payroll_excel_upload:
				header["logo_url"] = get_payroll_sheet_header(
					effective_company, title_label, staff_upload, payroll_sheet_type=effective_sheet_type
				).get("logo_url")
				header["logo_missing"] = not bool(header.get("logo_url"))

	if effective_sheet_type == "Lumpsum":
		layout = "lumpsum"
	elif effective_sheet_type == "Variable":
		layout = "variable"
	else:
		layout = "staff_payroll"
	grand_total_label = f"GRAND TOTAL_{month.strftime('%B').upper()} {month.year}"
	return {
		**header,
		"layout": layout,
		"payroll_sheet_type": effective_sheet_type,
		"filters_applied": {
			"payroll_month": month.isoformat(),
			"payroll_sheet_type": payroll_sheet_type or effective_sheet_type,
			"company": effective_company,
			"requested_payroll_month": normalize_payroll_month(payroll_month).isoformat()
			if normalize_payroll_month(payroll_month)
			else payroll_month,
		},
		"payroll_month": month.isoformat(),
		"month_label": month.strftime("%B").upper(),
		"grand_total_label": grand_total_label,
		"generated_approval": _generated_approval(effective_company, month, effective_sheet_type),
		"signed_payrolls": _signed_payroll_files(effective_company, month),
		"currency": currency or "RWF",
		"rows": rows,
		"totals": totals,
		"count": len(rows),
		"footer": footer,
	}


@frappe.whitelist()
def delete_payroll_for_filters(
	payroll_month: str,
	company: str | None = None,
	payroll_sheet_type: str | None = "Staff Payroll",
):
	"""Cancel and delete submitted Imported Payroll Records for the dashboard filters."""
	throw_if_not_hr_payroll()
	from hrms.payroll.payroll_import.salary_access import throw_if_salary_locked

	throw_if_salary_locked()
	if not payroll_month:
		frappe.throw(_("Payroll Month is required."))
	if not frappe.has_permission("Imported Payroll Record", "delete"):
		frappe.throw(_("Not permitted to delete payroll records."), frappe.PermissionError)

	month = normalize_payroll_month(payroll_month)
	if not month:
		frappe.throw(_("Payroll Month is required."))

	filters: dict = {"docstatus": 1, "payroll_month": month}
	if company:
		filters["company"] = company
	if payroll_sheet_type and payroll_sheet_type not in ("All", ""):
		filters["payroll_sheet_type"] = payroll_sheet_type

	names = frappe.get_all("Imported Payroll Record", filters=filters, pluck="name")
	if not names:
		return {"deleted": 0, "message": _("No submitted payroll records matched these filters.")}

	deleted = 0
	for name in names:
		doc = frappe.get_doc("Imported Payroll Record", name)
		if doc.docstatus == 1:
			doc.flags.ignore_permissions = True
			doc.cancel()
		frappe.delete_doc("Imported Payroll Record", name, force=1, ignore_permissions=True)
		deleted += 1

	frappe.db.commit()
	sheet = payroll_sheet_type or _("All sheet types")
	company_part = company or _("all companies")
	return {
		"deleted": deleted,
		"message": _("Deleted {0} payroll record(s) for {1}, {2}, {3}.").format(
			deleted, company_part, month.strftime("%B %Y"), sheet
		),
	}
