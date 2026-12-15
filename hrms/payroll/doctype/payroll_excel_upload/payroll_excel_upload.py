# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, now_datetime

from hrms.payroll.payroll_import.payroll_access import throw_if_not_hr_payroll
from hrms.payroll.payroll_import.payroll_employee_link import (
	compact_payroll_id,
	sql_compact_payroll_id,
	find_employee_for_payroll_id,
)
from hrms.payroll.payroll_import.payroll_excel_parser import parse_payroll_excel
from hrms.payroll.payroll_import.payroll_month_utils import (
	normalize_employee_id_number,
	normalize_payroll_month,
	payroll_period_label_for_month,
)
from hrms.payroll.payroll_import.payroll_sheet_layout import (
	save_payroll_sheet_logo_from_excel,
	sync_company_logo_from_payroll_excel,
	sync_payroll_sheet_layout_from_upload,
)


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


class PayrollExcelUpload(Document):
	def validate(self):
		if self.payroll_sheet_type not in ("Staff Payroll", "Lumpsum", "Variable"):
			self.payroll_sheet_type = "Staff Payroll"
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_value(
				"Company", {}, "name"
			)
		if self.payroll_year and self.payroll_month_name in PAYROLL_MONTHS:
			month_number = PAYROLL_MONTHS.index(self.payroll_month_name) + 1
			self.payroll_month = f"{self.payroll_year}-{month_number:02d}-01"
		month = normalize_payroll_month(self.payroll_month)
		if month:
			self.payroll_month = month
			self.payroll_year = str(month.year)
			self.payroll_month_name = PAYROLL_MONTHS[month.month - 1]
		self._validate_signed_payroll()

	def _validate_signed_payroll(self) -> None:
		if not self.signed_payroll:
			return
		url = self.signed_payroll.lower().split("?")[0]
		if not url.endswith((".pdf", ".xlsx", ".xls")):
			frappe.throw(_("Signed Payroll must be a PDF or Excel file."))


@frappe.whitelist()
def refresh_sheet_layout_from_excel(docname: str):
	"""Re-read logo and signature block from the attached Excel file."""
	throw_if_not_hr_payroll()
	if sync_payroll_sheet_layout_from_upload(docname):
		return {"ok": True}
	frappe.throw(_("Could not refresh sheet layout. Check that Payroll Excel File is attached."))


@frappe.whitelist()
def import_payroll_excel(docname: str):
	throw_if_not_hr_payroll()
	doc = frappe.get_doc("Payroll Excel Upload", docname)
	if doc.status in ("Pending DAF", "Pending MD", "Approved"):
		frappe.throw(
			_("This file is {0}. Reject it or wait until it is rejected before importing again.").format(
				doc.status
			)
		)
	if not doc.payroll_file:
		frappe.throw(_("Attach an Excel file, or use Generate from Employee data."))

	file_path = frappe.get_doc("File", {"file_url": doc.payroll_file}).get_full_path()

	try:
		parsed = parse_payroll_excel(file_path)
	except Exception:
		doc.status = "Failed"
		doc.import_log = frappe.get_traceback()
		doc.save(ignore_permissions=True)
		frappe.db.commit()
		raise

	detected_type = parsed.get("payroll_sheet_type") or "Staff Payroll"
	log_lines: list[str] = []
	if doc.payroll_sheet_type not in ("Staff Payroll", "Lumpsum", "Variable"):
		frappe.throw(_("Select Payroll Sheet Type: Staff Payroll, Lumpsum, or Variable."))
	if detected_type == "Variable":
		doc.payroll_sheet_type = "Variable"
	if doc.payroll_sheet_type != detected_type:
		log_lines.append(
			_("Note: Excel looks like {0}; import uses selected type {1}.").format(
				detected_type, doc.payroll_sheet_type
			)
		)
	selected_month = normalize_payroll_month(doc.payroll_month)
	parsed_month = normalize_payroll_month(parsed.get("payroll_month"))
	if selected_month:
		doc.payroll_month = selected_month
		if parsed_month and parsed_month != selected_month:
			log_lines.append(
				_("Using selected payroll month {0} (Excel suggests {1}).").format(
					selected_month.isoformat(), parsed_month.isoformat()
				)
			)
	elif parsed_month:
		doc.payroll_month = parsed_month
	else:
		frappe.throw(
			_(
				"Please set Payroll Month on this form before importing, or add the month to the Excel title (e.g. September 2026)."
			)
		)

	if parsed.get("sheet_title"):
		doc.payroll_period_label = parsed.get("sheet_title")
	elif parsed.get("payroll_period_label"):
		doc.payroll_period_label = parsed.get("payroll_period_label")
	elif not doc.payroll_period_label:
		doc.payroll_period_label = payroll_period_label_for_month(doc.payroll_month)

	if parsed.get("sheet_footer"):
		doc.payroll_sheet_footer = parsed.get("sheet_footer")

	upload_sheet_type = doc.payroll_sheet_type
	upload_month = doc.payroll_month
	period_banner = doc.payroll_period_label
	upload_footer = doc.payroll_sheet_footer

	try:
		save_payroll_sheet_logo_from_excel(file_path, doc.name)
	except Exception:
		log_lines.append(_("Note: Sheet logo from Excel was not saved (see Error Log)."))
		frappe.log_error(title="Payroll import sheet logo")
	if doc.company:
		try:
			sync_company_logo_from_payroll_excel(file_path, doc.company)
		except Exception:
			log_lines.append(_("Note: Company logo from Excel was not saved (see Error Log)."))
			frappe.log_error(title="Payroll import company logo")
	doc.reload()
	doc.payroll_sheet_type = upload_sheet_type
	doc.payroll_month = upload_month
	doc.payroll_period_label = period_banner
	if upload_footer:
		doc.payroll_sheet_footer = upload_footer

	log_lines.append(_("Sheet type: {0}").format(doc.payroll_sheet_type))
	col_map = parsed.get("column_map") or {}
	if col_map:
		log_lines.append(_("Column mapping: {0}").format(", ".join(f"{k}→{v}" for k, v in sorted(col_map.items()))))
	unmapped = parsed.get("unmapped_headers") or []
	if unmapped:
		log_lines.append(
			_("Unmapped Excel columns (add a field on Imported Payroll Record to import them): {0}").format(
				", ".join(unmapped)
			)
		)
	created = 0

	for row in parsed.get("records") or []:
		if period_banner:
			row["payroll_period_label"] = period_banner
		try:
			created += _upsert_payroll_record(doc, row)
			log_lines.append(_("Imported {0} ({1})").format(row.get("employee_name"), row.get("employee_id_number")))
		except Exception as e:
			log_lines.append(
				_("Failed {0}: {1}").format(row.get("employee_id_number") or row.get("employee_name"), str(e))
			)

	doc.imported_records = created
	doc.status = "Imported" if created else "Failed"
	_clear_approval_fields(doc)
	doc.import_log = "\n".join(log_lines)
	doc.flags.ignore_permissions = True
	doc.flags.ignore_version = True
	doc.save()
	frappe.db.commit()

	return {"imported": created, "log": doc.import_log}


@frappe.whitelist()
def generate_payroll_from_hr(docname: str, employee: str | None = None, source_award=None):
	"""Fill this month from Employee packages / lumpsum / Payroll Awards. No Excel required."""
	throw_if_not_hr_payroll()
	if not frappe.db.exists("Payroll Excel Upload", docname):
		frappe.throw(_("Payroll month record {0} was missing. Click Generate payroll again.").format(docname))
	doc = frappe.get_doc("Payroll Excel Upload", docname)
	doc.flags.ignore_permissions = True
	throw_if_payroll_month_not_started(doc.payroll_year, doc.payroll_month_name)
	if doc.status in ("Pending DAF", "Pending MD", "Approved"):
		frappe.throw(
			_("This payroll is {0}. Reject it before generating again.").format(doc.status)
		)
	from hrms.payroll.payroll_import.muganga_payroll_generate import generate_from_hr

	rows, title = generate_from_hr(doc, employee=employee, source_award=source_award)
	log_lines = [_("Generated from Employee data (no Excel)."), _("Sheet type: {0}").format(doc.payroll_sheet_type)]
	created = 0
	for row in rows:
		try:
			created += _upsert_payroll_record(doc, row)
			log_lines.append(_("Generated {0} ({1})").format(row.get("employee_name"), row.get("employee_id_number")))
		except Exception as e:
			log_lines.append(
				_("Failed {0}: {1}").format(row.get("employee_id_number") or row.get("employee_name"), str(e))
			)
	doc.payroll_period_label = title
	if doc.meta.has_field("payroll_source"):
		doc.payroll_source = "Generated"
	total_on_upload = created
	if employee:
		total_on_upload = frappe.db.count(
			"Imported Payroll Record",
			{"payroll_excel_upload": doc.name, "docstatus": ["<", 2]},
		)
	doc.imported_records = total_on_upload
	doc.status = "Imported" if created or total_on_upload else "Failed"
	_clear_approval_fields(doc)
	doc.import_log = "\n".join(log_lines)
	doc.flags.ignore_permissions = True
	doc.flags.ignore_version = True
	doc.save()
	if created:
		try:
			_attach_generated_excel(doc)
		except Exception:
			log_lines.append(_("Note: Excel export file was not attached (see Error Log)."))
			frappe.log_error(title="Generated payroll Excel attach")
			doc.db_set("import_log", "\n".join(log_lines), update_modified=False)
	frappe.db.commit()
	return {"imported": created, "log": doc.import_log, "name": doc.name}


def _attach_generated_excel(doc) -> None:
	from frappe.utils.file_manager import save_file

	from hrms.payroll.payroll_import.payroll_month_export import (
		build_payroll_month_excel,
		build_variable_month_excel,
	)

	month = normalize_payroll_month(doc.payroll_month)
	if not month:
		return
	sheet = doc.payroll_sheet_type or "Staff Payroll"
	if sheet == "Variable":
		content = build_variable_month_excel(month, company=doc.company)
		prefix = "Variable_Pay"
	else:
		content = build_payroll_month_excel(month, company=doc.company, payroll_sheet_type=sheet)
		prefix = "Lumpsum_Payroll" if sheet == "Lumpsum" else "Staff_Payroll"
	filename = f"{prefix}_{month.strftime('%Y-%m')}.xlsx"
	file_doc = save_file(
		filename,
		content,
		"Payroll Excel Upload",
		doc.name,
		is_private=1,
		df="payroll_file",
	)
	doc.db_set("payroll_file", file_doc.file_url, update_modified=False)


def throw_if_payroll_month_not_started(payroll_year, payroll_month_name) -> None:
	"""A month can be generated only after that month has started."""
	if payroll_month_name not in PAYROLL_MONTHS:
		frappe.throw(_("Month is required."))
	year = int(payroll_year)
	month_number = PAYROLL_MONTHS.index(payroll_month_name) + 1
	today = getdate()
	if (year, month_number) > (today.year, today.month):
		frappe.throw(
			_("Payroll for {0} {1} cannot be generated yet. Generate it when that month starts.").format(
				payroll_month_name, year
			)
		)


@frappe.whitelist()
def run_month_payroll(company: str, payroll_year: str, payroll_month_name: str):
	"""Write payroll rows from Employee packages. Does not create a Payroll Excel Upload."""
	throw_if_not_hr_payroll()
	throw_if_payroll_month_not_started(payroll_year, payroll_month_name)
	if not company:
		frappe.throw(_("Company is required."))
	created = []
	notes = []
	for sheet in ("Staff Payroll", "Lumpsum", "Variable"):
		try:
			result = _write_generated_sheet(company, payroll_year, payroll_month_name, sheet)
			if not result.get("imported"):
				if sheet == "Staff Payroll":
					frappe.throw(
						_(
							"No employees have a Basic salary on the Staff payroll package. "
							"Fill Basic salary, Save, then generate."
						)
					)
				notes.append(_("{0} skipped (no employees / awards).").format(sheet))
				continue
			created.append(result)
			if result.get("skipped"):
				notes.append(
					_("{0}: left {1} Excel-approved row(s) unchanged.").format(sheet, result["skipped"])
				)
		except Exception as e:
			if sheet != "Staff Payroll":
				notes.append(_("{0} skipped: {1}").format(sheet, e))
				continue
			notes.append(f"{sheet}: {e}")
	if not created:
		frappe.throw(
			_("Nothing generated. {0}").format(
				" ".join(notes) or _("Fill Basic salary on Staff payroll package, then Save the Employee.")
			)
		)
	return {"created": created, "notes": notes}


@frappe.whitelist()
def generate_payroll_from_employee(
	employee: str,
	payroll_year: str,
	payroll_month_name: str,
	scope: str | None = None,
):
	"""Run auto payroll from the Employee form (package, loans, lumpsum)."""
	throw_if_not_hr_payroll()
	if not employee:
		frappe.throw(_("Save the Employee first."))
	emp = frappe.get_doc("Employee", employee)
	company = emp.company
	if not company:
		frappe.throw(_("Set Company on this Employee."))
	throw_if_payroll_month_not_started(payroll_year, payroll_month_name)
	if (scope or "This Employee") == "All Employees":
		return run_month_payroll(company, payroll_year, payroll_month_name)

	from frappe.utils import flt

	sheets = []
	if flt(emp.get("payroll_basic_salary")) > 0:
		sheets.append("Staff Payroll")
	if int(emp.get("receives_lumpsum") or 0) and flt(emp.get("payroll_lumpsum_amount")) > 0:
		sheets.append("Lumpsum")
	has_award = frappe.db.exists(
		"DocType", "Payroll Award"
	) and frappe.db.exists(
		"Payroll Award",
		{
			"employee": employee,
			"company": company,
			"docstatus": 1,
			"payroll_month": f"{payroll_year}-{PAYROLL_MONTHS.index(payroll_month_name) + 1:02d}-01",
		},
	)
	if has_award:
		sheets.append("Variable")
	if not sheets:
		frappe.throw(
			_(
				"Fill Basic salary under Staff payroll package, or tick Include on lumpsum payroll "
				"and set Monthly lumpsum amount, then Save."
			)
		)

	created = []
	notes = []
	for sheet in sheets:
		try:
			result = _write_generated_sheet(
				company, payroll_year, payroll_month_name, sheet, employee=employee
			)
			if result.get("imported"):
				created.append(result)
			if result.get("skipped"):
				notes.append(
					_("{0}: left Excel-approved row(s) unchanged.").format(sheet)
				)
		except Exception as e:
			notes.append(f"{sheet}: {e}")
	if not created:
		frappe.throw(_("Nothing generated. {0}").format(" ".join(notes)))
	return {"created": created, "notes": notes, "employee": emp.employee_name}


@frappe.whitelist()
def generate_payroll_from_employees(
	employees=None,
	company: str | None = None,
	payroll_year: str | None = None,
	payroll_month_name: str | None = None,
):
	"""Employee list: everyone with a Staff payroll package. Does not create a Payroll Excel Upload."""
	throw_if_not_hr_payroll()
	if not company:
		company = frappe.defaults.get_user_default("Company") or frappe.db.get_value("Company", {}, "name")
	return run_month_payroll(company, payroll_year, payroll_month_name)


def _write_generated_sheet(
	company: str,
	year: str,
	month_name: str,
	sheet: str,
	employee: str | None = None,
	source_award=None,
) -> dict:
	"""Insert Imported Payroll Record rows from Employee data. No Payroll Excel Upload."""
	from types import SimpleNamespace

	from hrms.payroll.payroll_import.generated_payroll import (
		generated_sheet_is_locked,
		reset_generated_approval,
	)
	from hrms.payroll.payroll_import.muganga_payroll_generate import generate_from_hr

	throw_if_payroll_month_not_started(year, month_name)
	month_number = PAYROLL_MONTHS.index(month_name) + 1
	payroll_month = f"{year}-{month_number:02d}-01"
	if generated_sheet_is_locked(company, payroll_month, sheet):
		return {
			"name": None,
			"payroll_sheet_type": sheet,
			"imported": 0,
			"skipped": 1,
		}
	preview = SimpleNamespace(
		payroll_sheet_type=sheet, payroll_month=payroll_month, company=company
	)
	rows, title = generate_from_hr(preview, employee=employee, source_award=source_award)
	batch = SimpleNamespace(
		name=None,
		company=company,
		payroll_sheet_type=sheet,
		payroll_month=payroll_month,
		payroll_period_label=title,
	)
	imported = 0
	skipped = 0
	for row in rows:
		employee_id = normalize_employee_id_number(row.get("employee_id_number"))
		existing = _existing_payroll_record(employee_id, payroll_month, sheet)
		if existing and _record_locked_by_excel_upload(existing):
			skipped += 1
			continue
		imported += _upsert_payroll_record(batch, row)
	if imported:
		reset_generated_approval(company, payroll_month, sheet)
	frappe.db.commit()
	return {
		"name": None,
		"payroll_sheet_type": sheet,
		"imported": imported,
		"skipped": skipped,
	}


def _record_locked_by_excel_upload(record_name: str) -> bool:
	upload = frappe.db.get_value("Imported Payroll Record", record_name, "payroll_excel_upload")
	if not upload:
		return False
	status = frappe.db.get_value("Payroll Excel Upload", upload, "status")
	return status in ("Pending DAF", "Pending MD", "Approved")


def _assert_month_not_locked(company: str, year: str, month_name: str) -> None:
	"""Excel upload and auto payroll share one month. Approved / in-approval months stay locked."""
	if month_name not in PAYROLL_MONTHS:
		frappe.throw(_("Select a valid month."))
	month_number = PAYROLL_MONTHS.index(month_name) + 1
	payroll_month = f"{year}-{month_number:02d}-01"
	filters = {
		"payroll_month": payroll_month,
		"status": ["in", ["Pending DAF", "Pending MD", "Approved"]],
	}
	if company:
		filters["company"] = company
	blocked = frappe.get_all(
		"Payroll Excel Upload",
		filters=filters,
		fields=["payroll_sheet_type", "status", "payroll_source"],
		limit=1,
	)
	if not blocked:
		return
	source = (blocked[0].payroll_source or "Excel").strip() or "Excel"
	frappe.throw(
		_(
			"{0} {1} is already {2} ({3} payroll). "
			"Generate from Employee uses the same month as Excel upload, so it cannot replace an approved month. "
			"Pick a month that is not approved, or reject that payroll first."
		).format(month_name, year, blocked[0].status, source)
	)


def _get_or_create_month_upload(company: str, year: str, month_name: str, sheet: str) -> str:
	month_number = PAYROLL_MONTHS.index(month_name) + 1
	payroll_month = f"{year}-{month_number:02d}-01"
	_assert_month_not_locked(company, year, month_name)
	existing = frappe.get_all(
		"Payroll Excel Upload",
		filters={
			"company": company,
			"payroll_month": payroll_month,
			"payroll_sheet_type": sheet,
			"status": ["in", ["Draft", "Imported", "Failed", "Rejected"]],
		},
		pluck="name",
		limit=1,
		ignore_permissions=True,
	)
	if existing and frappe.db.exists("Payroll Excel Upload", existing[0]):
		return existing[0]
	doc = frappe.new_doc("Payroll Excel Upload")
	doc.company = company
	doc.payroll_sheet_type = sheet
	doc.payroll_year = str(year)
	doc.payroll_month_name = month_name
	doc.payroll_month = payroll_month
	doc.status = "Draft"
	if doc.meta.has_field("payroll_source"):
		doc.payroll_source = "Generated"
	doc.flags.ignore_permissions = True
	doc.insert()
	frappe.db.commit()
	return doc.name


def _clear_approval_fields(doc) -> None:
	for field in (
		"submitted_by",
		"submitted_for_approval_on",
		"daf_approved_by",
		"daf_approved_on",
		"md_approved_by",
		"md_approved_on",
		"rejection_reason",
	):
		if doc.meta.has_field(field):
			doc.set(field, None)


def _reload_upload(docname: str):
	return frappe.get_doc("Payroll Excel Upload", docname)


@frappe.whitelist()
def submit_payroll_excel_for_approval(docname: str):
	throw_if_not_hr_payroll()
	doc = _reload_upload(docname)
	if doc.status != "Imported":
		frappe.throw(_("Generate payroll or import Excel before sending it for approval."))
	if not doc.imported_records:
		frappe.throw(_("No payroll rows were generated or imported."))
	if not doc.signed_payroll:
		frappe.throw(_("Attach the signed payroll (PDF or Excel) so DAF and MD can match it to this upload."))
	doc.submitted_by = frappe.session.user
	doc.submitted_for_approval_on = now_datetime()
	doc.rejection_reason = None
	doc.daf_approved_by = None
	doc.daf_approved_on = None
	doc.md_approved_by = None
	doc.md_approved_on = None
	doc.status = "Pending DAF"
	doc.flags.ignore_permissions = True
	doc.save()
	frappe.db.commit()
	from hrms.payroll.payroll_import.payroll_excel_upload_email import notify_payroll_excel_approval

	notify_payroll_excel_approval(doc, "DAF")
	return {"status": doc.status}


@frappe.whitelist()
def daf_approve_payroll_excel(docname: str):
	from hrms.payroll.payroll_import.payroll_signoff import throw_if_not_daf

	throw_if_not_daf(_("Only DAF can approve this payroll Excel."))
	doc = _reload_upload(docname)
	if doc.status != "Pending DAF":
		frappe.throw(_("Only payroll Excel waiting for DAF can be approved."))
	if not doc.signed_payroll:
		frappe.throw(_("Signed payroll must be attached before approval."))
	doc.daf_approved_by = frappe.session.user
	doc.daf_approved_on = now_datetime()
	doc.rejection_reason = None
	doc.status = "Pending MD"
	doc.flags.ignore_permissions = True
	doc.save()
	frappe.db.commit()
	from hrms.payroll.payroll_import.payroll_excel_upload_email import notify_payroll_excel_approval

	notify_payroll_excel_approval(doc, "MD")
	return {"status": doc.status}


@frappe.whitelist()
def md_approve_payroll_excel(docname: str):
	from hrms.payroll.payroll_import.payroll_signoff import throw_if_not_md

	throw_if_not_md(_("Only MD can approve this payroll Excel."))
	doc = _reload_upload(docname)
	if doc.status != "Pending MD":
		frappe.throw(_("Only payroll Excel waiting for MD can be approved."))
	if not doc.signed_payroll:
		frappe.throw(_("Signed payroll must be attached before approval."))
	doc.md_approved_by = frappe.session.user
	doc.md_approved_on = now_datetime()
	doc.rejection_reason = None
	doc.status = "Approved"
	doc.flags.ignore_permissions = True
	doc.save()
	frappe.db.commit()
	from hrms.payroll.payroll_import.payroll_excel_upload_email import notify_payroll_excel_approved

	notify_payroll_excel_approved(doc)
	return {"status": doc.status}


@frappe.whitelist()
def reject_payroll_excel(docname: str, rejection_reason: str | None = None):
	from hrms.payroll.payroll_import.payroll_signoff import user_has_daf_access, user_has_md_access

	doc = _reload_upload(docname)
	if doc.status not in ("Pending DAF", "Pending MD"):
		frappe.throw(_("Only payroll Excel waiting for approval can be rejected."))
	if doc.status == "Pending DAF" and not user_has_daf_access():
		frappe.throw(_("Only DAF can reject this payroll Excel."), frappe.PermissionError)
	if doc.status == "Pending MD" and not user_has_md_access():
		frappe.throw(_("Only MD can reject this payroll Excel."), frappe.PermissionError)
	doc.status = "Rejected"
	doc.rejection_reason = (rejection_reason or "").strip() or _("Rejected")
	doc.flags.ignore_permissions = True
	doc.save()
	frappe.db.commit()
	from hrms.payroll.payroll_import.payroll_excel_upload_email import notify_payroll_excel_rejected

	notify_payroll_excel_rejected(doc)
	return {"status": doc.status}


def _staff_payroll_row_for_lumpsum(record, employee_id: str, payroll_month) -> dict | None:
	filters = {
		"payroll_month": payroll_month,
		"payroll_sheet_type": "Staff Payroll",
		"docstatus": 1,
	}
	account = str(getattr(record, "account_number", None) or "").strip()
	if account:
		filters["account_number"] = account
	else:
		filters["employee_id_number"] = employee_id
	return frappe.db.get_value(
		"Imported Payroll Record",
		filters,
		[
			"employee",
			"employee_id_number",
			"employee_name",
			"date_of_joining",
			"department",
			"position",
		],
		as_dict=True,
	)


def _backfill_lumpsum_from_staff_payroll(record, employee_id: str, payroll_month, sheet_type: str) -> None:
	if sheet_type != "Lumpsum" or not payroll_month:
		return
	staff = _staff_payroll_row_for_lumpsum(record, employee_id, payroll_month)
	if not staff:
		return
	if staff.employee:
		record.employee = staff.employee
	if staff.employee_id_number and not record.employee_id_number:
		record.employee_id_number = staff.employee_id_number
	if not record.date_of_joining and staff.date_of_joining:
		record.date_of_joining = staff.date_of_joining
	if staff.department:
		record.department = staff.department
	if staff.position and not record.position:
		record.position = staff.position


def _existing_payroll_record(employee_id: str, payroll_month, sheet_type: str) -> str | None:
	name = frappe.db.exists(
		"Imported Payroll Record",
		{
			"employee_id_number": employee_id,
			"payroll_month": payroll_month,
			"payroll_sheet_type": sheet_type,
		},
	)
	if name:
		return name
	compact = compact_payroll_id(employee_id)
	if not compact:
		return None
	found = frappe.db.sql(
		f"""
		SELECT name
		FROM `tabImported Payroll Record`
		WHERE payroll_month = %s
			AND payroll_sheet_type = %s
			AND docstatus < 2
			AND {sql_compact_payroll_id("employee_id_number")} = %s
		ORDER BY modified DESC
		LIMIT 1
		""",
		(payroll_month, sheet_type, compact),
		pluck=True,
	)
	return found[0] if found else None


def _upsert_payroll_record(upload_doc, row: dict) -> int:
	employee_id = normalize_employee_id_number(row.get("employee_id_number"))
	if not employee_id:
		frappe.throw(_("Missing employee ID"))

	payroll_month = normalize_payroll_month(row.get("payroll_month") or upload_doc.payroll_month)
	if not payroll_month:
		frappe.throw(_("Payroll Month is required on the upload or in the Excel title."))

	sheet_type = upload_doc.payroll_sheet_type or "Staff Payroll"
	name = _existing_payroll_record(employee_id, payroll_month, sheet_type)

	if name:
		existing = frappe.get_doc("Imported Payroll Record", name)
		if existing.docstatus == 1:
			existing.flags.ignore_permissions = True
			existing.cancel()
		frappe.delete_doc("Imported Payroll Record", name, force=1, ignore_permissions=True)

	record = frappe.new_doc("Imported Payroll Record")
	record.employee_id_number = employee_id

	record.update(
		{
			"employee_name": row.get("employee_name"),
			"date_of_joining": row.get("date_of_joining"),
			"position": row.get("position"),
			"department": row.get("department"),
			"payroll_sheet_type": sheet_type,
			"payroll_period_label": row.get("payroll_period_label") or upload_doc.payroll_period_label,
			"payroll_month": payroll_month,
			"company": upload_doc.company,
			"currency": frappe.db.get_value("Company", upload_doc.company, "default_currency")
			if upload_doc.company
			else None,
			"payroll_excel_upload": getattr(upload_doc, "name", None) or None,
			"basic_salary": row.get("basic_salary"),
			"gross_bonus": row.get("gross_bonus"),
			"transport_allowance": row.get("transport_allowance"),
			"itc_allowance": row.get("itc_allowance"),
			"ict_allowance": row.get("ict_allowance"),
			"gross_salary": row.get("gross_salary"),
			"paye": row.get("paye"),
			"pension_employee": row.get("pension_employee"),
			"pension_employer": row.get("pension_employer"),
			"oh_employer": row.get("oh_employer"),
			"maternity_employee": row.get("maternity_employee"),
			"maternity_employer": row.get("maternity_employer"),
			"net_before_cbhi": row.get("net_before_cbhi"),
			"cbhi": row.get("cbhi"),
			"net_salary": row.get("net_salary"),
			"muganga_sacco_social_fund": row.get("muganga_sacco_social_fund"),
			"rpf": row.get("rpf"),
			"brd_loan": row.get("brd_loan"),
			"sport_subscription": row.get("sport_subscription"),
			"insurance_sanlam": row.get("insurance_sanlam"),
			"insurance_prime": row.get("insurance_prime"),
			"other_deductions": row.get("other_deductions"),
			"total_deductions": row.get("total_deductions"),
			"net_paid": row.get("net_paid"),
			"compulsory_saving": row.get("compulsory_saving"),
			"compulsory_saving_account": row.get("compulsory_saving_account"),
			"take_home": row.get("take_home"),
			"account_number": row.get("account_number"),
			"bank": row.get("bank"),
		}
	)

	employee = find_employee_for_payroll_id(employee_id)
	if employee:
		record.employee = employee
		record.department = record.department or frappe.db.get_value("Employee", employee, "department")

	_backfill_lumpsum_from_staff_payroll(record, employee_id, payroll_month, sheet_type)

	if record.docstatus == 1:
		record.flags.ignore_permissions = True
		record.cancel()
	record.save(ignore_permissions=True)
	if not record.currency and record.company:
		record.db_set(
			"currency",
			frappe.db.get_value("Company", record.company, "default_currency") or "RWF",
			update_modified=False,
		)
	record.flags.ignore_permissions = True
	record.submit()
	if not frappe.db.get_value("Imported Payroll Record", record.name, "currency"):
		frappe.db.set_value(
			"Imported Payroll Record",
			record.name,
			"currency",
			frappe.db.get_value("Company", record.company, "default_currency") or "RWF",
			update_modified=False,
		)
	return 1
