# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

from __future__ import annotations

import io
import frappe
from frappe import _
from frappe.utils import add_months, flt, getdate

from hrms.payroll.payroll_import.payroll_month_utils import normalize_payroll_month
from hrms.payroll.payroll_import.payroll_sheet_layout import (
	ensure_payroll_sheet_layout,
	get_company_logo_path,
	get_payroll_excel_upload_for_month,
	get_payroll_sheet_footer,
)

# (field, column label, is_numeric)
DATA_COLUMNS: list[tuple[str | None, str, bool]] = [
	("employee_id_number", "ID NUMBER", False),
	("employee_name", "NAMES", False),
	("date_of_joining", "Date of Joining", False),
	("department", "DEPARTMENT", False),
	("position", "POSITION", False),
	("basic_salary", "Basic salary", True),
	("transport_allowance", "Transport allowance CRO", True),
	("itc_allowance", "ITC allowance", True),
	("ict_allowance", "ICT allowance", True),
	("gross_salary", "Gross Salary", True),
	("paye", "PAYE(PAY AS YOU EARN)", True),
	("pension_employee", "Pension Employee 6%", True),
	("pension_employer", "Pension Employer 6%", True),
	("oh_employer", "OH Employer 2%", True),
	("maternity_employee", "Employee 0,3%", True),
	("maternity_employer", "Employer 0,3%", True),
	("net_before_cbhi", "Net before CBHI", True),
	("cbhi", "RSSB CBHI Scheme 0.5%", True),
	("net_salary", "Net Salary", True),
	("net_salary", "Net Salary", True),
	("muganga_sacco_social_fund", "MUGANGA SACCO SOCIAL FUND", True),
	("rpf", "RPF", True),
	("brd_loan", "BRD Scholar loan Repayment", True),
	("sport_subscription", "Sport Subscription reimbursement", True),
	("insurance_sanlam", "Sanlam", True),
	("insurance_prime", "Prime", True),
	("net_paid", "Net paid", True),
	("net_paid", "Net paid", True),
	("compulsory_saving", "Compulsory Saving", True),
	("compulsory_saving_account", "Compulsory saving Account", False),
	("take_home", "Take home", True),
	("account_number", "Account Number", False),
	("bank", "Beneficiary Bank", False),
]

MONEY_FORMAT = "#,##0.00"
YELLOW_HEADERS = {"Net Salary", "Net paid"}
TEXT_HEADERS = {
	"S/N",
	"ID NUMBER",
	"NAMES",
	"Date of Joining",
	"DEPARTMENT",
	"POSITION",
	"Account Number",
	"Beneficiary Bank",
	"Compulsory saving Account",
}
GREEN_HEADERS = {"Take home", "Compulsory Saving", "Compulsory saving Account"}
RSSB_LABELS = {
	"Pension Employee 6%",
	"Pension Employer 6%",
	"OH Employer 2%",
	"Employee 0,3%",
	"Employer 0,3%",
}
INSURANCE_LABELS = {"Sanlam", "Prime"}

# Column letters match DATA_COLUMNS starting at B (S/N is A).
# Statutory cells use the same formulas as Muganga's Staff / Lumpsum / Variable workbooks.
STAFF_PAYE_FORMULA = (
	'=ROUND(IF(K{r}<=60000,0,IF(K{r}<100000,(K{r}-60000)*10%,'
	'IF(K{r}<200000,4000+(K{r}-100000)*20%,IF(K{r}>200000,24000+(K{r}-200000)*30%)))),2)'
)
STAFF_FORMULAS = {
	11: "=ROUND(G{r}+H{r}+I{r}+J{r},2)",
	12: STAFF_PAYE_FORMULA,
	13: "=ROUND(K{r}*6%,2)",
	14: "=ROUND(K{r}*6%,2)",
	15: "=ROUND((K{r}-H{r})*2%,2)",
	16: "=ROUND((K{r}-H{r})*0.3%,2)",
	17: "=ROUND((K{r}-H{r})*0.3%,2)",
	18: "=ROUND(K{r}-L{r}-M{r}-P{r},2)",
	19: "=ROUND(R{r}*0.5%,2)",
	20: "=ROUND(R{r}-S{r},2)",
	21: "=T{r}",
	22: "=IF(T{r}<=300000,1000,IF(T{r}<=500000,2000,IF(T{r}<=700000,3000,IF(T{r}<=1000000,4000,5000))))",
	28: "=ROUND(T{r}-V{r}-W{r}-X{r}-Y{r}-Z{r}-AA{r},2)",
	29: "=AB{r}",
	30: "=ROUND(AC{r}*5%,2)",
	32: "=ROUND(AC{r}-AD{r},2)",
}
LUMPSUM_FORMULAS = {
	8: "=ROUND(G{r}*30%,2)",
	9: "=ROUND(G{r}*6%,2)",
	10: "=ROUND(G{r}*6%,2)",
	11: "=ROUND(G{r}-H{r}-I{r},2)",
}
VARIABLE_FORMULAS = {
	8: "=G{r}",
	9: "=ROUND(H{r}*30%,2)",
	10: "=ROUND(H{r}*6%,2)",
	11: "=ROUND(H{r}*6%,2)",
	12: "=ROUND(H{r}*2%,2)",
	13: "=ROUND(H{r}*0.3%,2)",
	14: "=ROUND(H{r}*0.3%,2)",
	15: "=ROUND(H{r}-I{r}-J{r}-M{r},2)",
	16: "=ROUND(O{r}*0.5%,2)",
	17: "=ROUND(O{r}-P{r},2)",
}

LUMPSUM_DATA_COLUMNS: list[tuple[str | None, str, bool]] = [
	("employee_id_number", "ID NUMBER", False),
	("employee_name", "NAMES", False),
	("date_of_joining", "Date of Joining", False),
	("department", "DEPARTMENT", False),
	("position", "POSITION", False),
	("gross_salary", "Gross Lumpsum", True),
	("paye", "PAYE(PAY AS YOU EARN)", True),
	("pension_employee", "Pension Employee 6%", True),
	("pension_employer", "Pension Employer 6%", True),
	("net_salary", "Net Salary", True),
	("account_number", "Account Number", False),
	("bank", "Beneficiary Bank", False),
]


def build_payroll_month_excel(
	payroll_month: str,
	company: str | None = None,
	payroll_sheet_type: str = "Staff Payroll",
) -> bytes:
	if payroll_sheet_type == "Lumpsum":
		return build_lumpsum_month_excel(payroll_month, company=company)
	try:
		from openpyxl import Workbook
		from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
		from openpyxl.utils import get_column_letter
	except ImportError:
		frappe.throw(_("openpyxl is required. Install: pip install openpyxl"))

	month = normalize_payroll_month(payroll_month)
	if not month:
		frappe.throw(_("Payroll Month is required."))
	records = _fetch_records(month, company, "Staff Payroll")
	if not records:
		frappe.throw(_("No submitted payroll records for {0}.").format(month.strftime("%B %Y")))

	effective_company = company or records[0].get("company")
	period_label = records[0].get("payroll_period_label") or month.strftime("%B %Y")
	prev_month = getdate(add_months(month, -1))
	prev_records = _fetch_records(prev_month, effective_company, "Staff Payroll")

	wb = Workbook()
	ws = wb.active
	ws.title = "STAFF PAYROLL"

	last_col = 1 + len(DATA_COLUMNS)
	thin = Side(style="thin", color="000000")
	border = Border(left=thin, right=thin, top=thin, bottom=thin)
	header_fill = PatternFill("solid", fgColor="D9D9D9")
	sub_fill = PatternFill("solid", fgColor="BFBFBF")
	yellow_fill = PatternFill("solid", fgColor="FFF2CC")
	green_fill = PatternFill("solid", fgColor="C6E0B4")
	title_font = Font(bold=True, size=14)
	header_font = Font(bold=True, size=9)

	payroll_excel_upload = get_payroll_excel_upload_for_month(effective_company, month, "Staff Payroll")
	ensure_payroll_sheet_layout(payroll_excel_upload, allow_sync=False)
	logo_path = get_company_logo_path(effective_company, payroll_excel_upload)
	if logo_path:
		try:
			from openpyxl.drawing.image import Image as XLImage

			img = XLImage(logo_path)
			img.height = 90
			img.width = 200
			ws.add_image(img, "A1")
			for r in range(1, 7):
				ws.row_dimensions[r].height = 18
		except Exception:
			frappe.log_error(title="Payroll Excel Logo")

	title_row = 7
	h1, h2, h3 = 8, 9, 10
	data_start = 11

	ws.merge_cells(start_row=title_row, start_column=2, end_row=title_row, end_column=last_col)
	title_cell = ws.cell(row=title_row, column=2, value=f"STAFF PAYROLL {period_label.upper()}")
	title_cell.font = title_font
	title_cell.alignment = Alignment(horizontal="center", vertical="center")

	rssb_cols = []
	ins_cols = []
	for idx, (_f, label, _n) in enumerate(DATA_COLUMNS, start=2):
		if label in RSSB_LABELS:
			rssb_cols.append(idx)
		if label in INSURANCE_LABELS:
			ins_cols.append(idx)

	rssb_start, rssb_end = rssb_cols[0], rssb_cols[-1]
	pension_cols = rssb_cols[:3]
	maternity_cols = rssb_cols[3:]
	ins_start, ins_end = ins_cols[0], ins_cols[-1]

	def style_header(cell, fill=None):
		cell.font = header_font
		horizontal = _header_horizontal(cell.value)
		cell.alignment = Alignment(
			horizontal=horizontal,
			vertical="center",
			wrap_text=cell.value not in TEXT_HEADERS,
		)
		cell.border = border
		cell.fill = fill or header_fill

	# S/N spans 3 header rows
	ws.cell(row=h1, column=1, value="S/N")
	ws.merge_cells(start_row=h1, start_column=1, end_row=h3, end_column=1)
	style_header(ws.cell(row=h1, column=1))

	for col in range(2, last_col + 1):
		label = DATA_COLUMNS[col - 2][1]
		in_rssb = col in rssb_cols
		in_ins = col in ins_cols

		if in_rssb:
			if col == rssb_start:
				ws.merge_cells(start_row=h1, start_column=rssb_start, end_row=h1, end_column=rssb_end)
				c = ws.cell(row=h1, column=rssb_start, value="RSSB CONTRIBUTIONS")
				style_header(c)
			if col == pension_cols[0]:
				ws.merge_cells(start_row=h2, start_column=pension_cols[0], end_row=h2, end_column=pension_cols[-1])
				c = ws.cell(row=h2, column=pension_cols[0], value="PENSION SCHEME + OH")
				style_header(c, sub_fill)
			if col == maternity_cols[0]:
				ws.merge_cells(start_row=h2, start_column=maternity_cols[0], end_row=h2, end_column=maternity_cols[-1])
				c = ws.cell(row=h2, column=maternity_cols[0], value="MATERNITY LEAVE BENEFITS")
				style_header(c, sub_fill)
			c = ws.cell(row=h3, column=col, value=label)
			fill = sub_fill if label.startswith(("Employee 0", "Employer 0", "OH Employer")) else header_fill
			style_header(c, fill)
			continue

		if in_ins:
			if col == ins_start:
				ws.merge_cells(start_row=h1, start_column=ins_start, end_row=h2, end_column=ins_end)
				c = ws.cell(row=h1, column=ins_start, value="INSURANCE DEDUCTIONS")
				style_header(c)
			c = ws.cell(row=h3, column=col, value=label)
			style_header(c, header_fill)
			continue

		ws.merge_cells(start_row=h1, start_column=col, end_row=h3, end_column=col)
		c = ws.cell(row=h1, column=col, value=label)
		if label in YELLOW_HEADERS:
			style_header(c, yellow_fill)
		elif label in GREEN_HEADERS:
			style_header(c, green_fill)
		else:
			style_header(c)

	# Data
	row_num = data_start
	for sn, record in enumerate(records, start=1):
		sn_cell = ws.cell(row=row_num, column=1, value=sn)
		sn_cell.border = border
		sn_cell.alignment = Alignment(horizontal="left", vertical="center")
		for cidx, (field, col_label, is_num) in enumerate(DATA_COLUMNS, start=2):
			cell = ws.cell(row=row_num, column=cidx)
			cell.border = border
			formula = STAFF_FORMULAS.get(cidx)
			if cidx == 24 and flt(record.get("brd_loan")):
				formula = "=ROUND(K{r}*8%,2)"
			if formula:
				cell.value = formula.format(r=row_num)
			else:
				cell.value = _export_input_value(record, field, is_num)
			if is_num:
				cell.number_format = MONEY_FORMAT
				cell.alignment = Alignment(horizontal="right", vertical="center")
			else:
				cell.alignment = Alignment(horizontal="left", vertical="center")
			if col_label in YELLOW_HEADERS:
				cell.fill = yellow_fill
			elif col_label in GREEN_HEADERS:
				cell.fill = green_fill
		row_num += 1

	data_end = row_num - 1
	if len(records) > 1:
		_write_total_row(
			ws,
			row_num,
			"S/TOTAL1",
			None,
			border,
			Font(bold=True, size=9),
			sum_start=data_start,
			sum_end=data_end,
		)
		row_num += 1

	_write_total_row(
		ws,
		row_num,
		f"GRAND TOTAL_{month.strftime('%B').upper()}",
		None,
		border,
		Font(bold=True, size=9),
		sum_start=data_start,
		sum_end=data_end,
	)
	row_num += 1

	if prev_records:
		current_totals = _sum_numeric_columns_for(records, DATA_COLUMNS)
		prev_totals = _sum_numeric_columns_for(prev_records, DATA_COLUMNS)
		_write_total_row(
			ws,
			row_num,
			f"GRAND TOTAL_{prev_month.strftime('%B').upper()}",
			prev_totals,
			border,
			Font(bold=True, size=9),
		)
		row_num += 1
		variance = {k: current_totals.get(k, 0) - prev_totals.get(k, 0) for k in current_totals}
		_write_total_row(
			ws, row_num, "Variance", variance, border, Font(bold=True, size=9, color="FF0000")
		)
		row_num += 1

	footer = _export_footer(
		effective_company, month, payroll_excel_upload, payroll_sheet_type="Staff Payroll"
	)
	row_num = _append_sheet_footer(ws, row_num, footer, last_col)

	ws.column_dimensions["A"].width = 5
	for i, (_field, _label, is_num) in enumerate(DATA_COLUMNS, start=2):
		ws.column_dimensions[get_column_letter(i)].width = 14 if is_num else 16

	buffer = io.BytesIO()
	wb.save(buffer)
	buffer.seek(0)
	return buffer.getvalue()


def build_lumpsum_month_excel(payroll_month: str, company: str | None = None) -> bytes:
	try:
		from openpyxl import Workbook
		from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
		from openpyxl.utils import get_column_letter
	except ImportError:
		frappe.throw(_("openpyxl is required. Install: pip install openpyxl"))

	month = normalize_payroll_month(payroll_month)
	if not month:
		frappe.throw(_("Payroll Month is required."))
	records = _fetch_records(month, company, "Lumpsum")
	if not records:
		frappe.throw(_("No submitted lumpsum payroll records for {0}.").format(month.strftime("%B %Y")))

	effective_company = company or records[0].get("company")
	period_label = records[0].get("payroll_period_label") or month.strftime("%B %Y")
	title_text = period_label.upper()
	if "LUMPSUM" not in title_text:
		title_text = f"LUMPSUM PAYROLL {title_text}"

	wb = Workbook()
	ws = wb.active
	ws.title = "LUMPSUM"
	last_col = 1 + len(LUMPSUM_DATA_COLUMNS)
	thin = Side(style="thin", color="000000")
	border = Border(left=thin, right=thin, top=thin, bottom=thin)
	header_fill = PatternFill("solid", fgColor="D9D9D9")
	yellow_fill = PatternFill("solid", fgColor="FFF2CC")
	green_fill = PatternFill("solid", fgColor="C6E0B4")
	title_font = Font(bold=True, size=14)
	header_font = Font(bold=True, size=9)

	payroll_excel_upload = get_payroll_excel_upload_for_month(effective_company, month, "Lumpsum")
	ensure_payroll_sheet_layout(payroll_excel_upload, allow_sync=False)
	logo_path = get_company_logo_path(effective_company, payroll_excel_upload)
	if not logo_path and effective_company:
		staff_upload = get_payroll_excel_upload_for_month(effective_company, month, "Staff Payroll")
		logo_path = get_company_logo_path(effective_company, staff_upload)
	if logo_path:
		try:
			from openpyxl.drawing.image import Image as XLImage

			img = XLImage(logo_path)
			img.height = 90
			img.width = 200
			ws.add_image(img, "A1")
			for r in range(1, 7):
				ws.row_dimensions[r].height = 18
		except Exception:
			frappe.log_error(title="Lumpsum Excel Logo")

	title_row = 7
	h1, h2 = 8, 9
	data_start = 10

	ws.merge_cells(start_row=title_row, start_column=2, end_row=title_row, end_column=last_col)
	title_cell = ws.cell(row=title_row, column=2, value=title_text)
	title_cell.font = title_font
	title_cell.alignment = Alignment(horizontal="center", vertical="center")

	pension_cols = []
	for idx, (_f, label, _n) in enumerate(LUMPSUM_DATA_COLUMNS, start=2):
		if label.startswith("Pension"):
			pension_cols.append(idx)

	def style_header(cell, fill=None):
		cell.font = header_font
		horizontal = _header_horizontal(cell.value)
		cell.alignment = Alignment(
			horizontal=horizontal,
			vertical="center",
			wrap_text=cell.value not in TEXT_HEADERS,
		)
		cell.border = border
		cell.fill = fill or header_fill

	ws.cell(row=h1, column=1, value="S/N")
	ws.merge_cells(start_row=h1, start_column=1, end_row=h2, end_column=1)
	style_header(ws.cell(row=h1, column=1))

	for col in range(2, last_col + 1):
		label = LUMPSUM_DATA_COLUMNS[col - 2][1]
		if col in pension_cols:
			if col == pension_cols[0]:
				ws.merge_cells(start_row=h1, start_column=pension_cols[0], end_row=h1, end_column=pension_cols[-1])
				c = ws.cell(row=h1, column=pension_cols[0], value="RSSB CONTRIBUTIONS")
				style_header(c)
			c = ws.cell(row=h2, column=col, value=label)
			style_header(c)
			continue
		ws.merge_cells(start_row=h1, start_column=col, end_row=h2, end_column=col)
		c = ws.cell(row=h1, column=col, value=label)
		if label == "Net Salary":
			style_header(c, yellow_fill)
		elif label == "Beneficiary Bank":
			style_header(c, green_fill)
		else:
			style_header(c)

	row_num = data_start
	for sn, record in enumerate(records, start=1):
		sn_cell = ws.cell(row=row_num, column=1, value=sn)
		sn_cell.border = border
		sn_cell.alignment = Alignment(horizontal="left", vertical="center")
		for cidx, (field, col_label, is_num) in enumerate(LUMPSUM_DATA_COLUMNS, start=2):
			cell = ws.cell(row=row_num, column=cidx)
			cell.border = border
			formula = LUMPSUM_FORMULAS.get(cidx)
			if formula:
				cell.value = formula.format(r=row_num)
			else:
				cell.value = _export_input_value(record, field, is_num)
			if is_num:
				cell.number_format = MONEY_FORMAT
				cell.alignment = Alignment(horizontal="right", vertical="center")
			else:
				cell.alignment = Alignment(horizontal="left", vertical="center")
			if col_label == "Net Salary":
				cell.fill = yellow_fill
			elif col_label == "Beneficiary Bank":
				cell.fill = green_fill
		row_num += 1

	_write_total_row(
		ws,
		row_num,
		f"GRAND TOTAL_{month.strftime('%B').upper()} {month.year}",
		None,
		border,
		Font(bold=True, size=9),
		columns=LUMPSUM_DATA_COLUMNS,
		sum_start=data_start,
		sum_end=row_num - 1,
	)
	row_num += 1

	footer = _export_footer(
		effective_company, month, payroll_excel_upload, payroll_sheet_type="Lumpsum"
	)
	row_num = _append_sheet_footer(ws, row_num, footer, last_col)

	ws.column_dimensions["A"].width = 5
	for i, (_field, _label, is_num) in enumerate(LUMPSUM_DATA_COLUMNS, start=2):
		ws.column_dimensions[get_column_letter(i)].width = 14 if is_num else 16

	buffer = io.BytesIO()
	wb.save(buffer)
	buffer.seek(0)
	return buffer.getvalue()


VARIABLE_COLUMNS: list[tuple[str, str, bool]] = [
	("employee_id_number", "ID NUMBER", False),
	("employee_name", "NAMES", False),
	("date_of_joining", "Date of Joining", False),
	("department", "DEPARTMENT", False),
	("position", "POSITION", False),
	("basic_salary", "Basic salary", True),
	("gross_salary", "Gross Salary", True),
	("paye", "PAYE(PAY AS YOU EARN)", True),
	("pension_employee", "Pension Employee 6%", True),
	("pension_employer", "Pension Employer 6%", True),
	("oh_employer", "OH Employer 2%", True),
	("maternity_employee", "Employee 0,3%", True),
	("maternity_employer", "Employer 0,3%", True),
	("net_before_cbhi", "Net before CBHI", True),
	("cbhi", "RSSB CBHI Scheme 0.5%", True),
	("take_home", "Net Take-home Salary", True),
	("account_number", "Account Number", False),
	("bank", "Beneficiary Bank", False),
]

NUM_HEADERS = {
	label
	for columns in (DATA_COLUMNS, LUMPSUM_DATA_COLUMNS, VARIABLE_COLUMNS)
	for _field, label, is_num in columns
	if is_num
}


def _header_horizontal(value) -> str:
	if value in TEXT_HEADERS:
		return "left"
	if value in NUM_HEADERS:
		return "right"
	return "center"


_VARIABLE_RSSB = {
	"Pension Employee 6%",
	"Pension Employer 6%",
	"OH Employer 2%",
	"Employee 0,3%",
	"Employer 0,3%",
}


def build_variable_month_excel(
	payroll_month: str,
	company: str | None = None,
	variable_type: str | None = None,
) -> bytes:
	"""Excel in the variable-pay template: title, grouped RSSB headers, grand total."""
	try:
		from openpyxl import Workbook
		from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
		from openpyxl.utils import get_column_letter
	except ImportError:
		frappe.throw(_("openpyxl is required. Install: pip install openpyxl"))

	month = normalize_payroll_month(payroll_month)
	if not month:
		frappe.throw(_("Payroll Month is required."))

	filters: dict = {"docstatus": 1, "payroll_month": month, "payroll_sheet_type": "Variable"}
	if company:
		filters["company"] = company
	if variable_type:
		filters["payroll_period_label"] = variable_type
	fields = list({col[0] for col in VARIABLE_COLUMNS})
	fields.extend(["payroll_period_label", "company", "net_salary", "payroll_excel_upload"])
	records = frappe.get_all(
		"Imported Payroll Record",
		filters=filters,
		fields=fields,
		order_by="payroll_period_label asc, employee_name asc",
		limit_page_length=0,
	)
	if not records:
		frappe.throw(_("No variable pay uploaded for this filter."))

	groups: dict[str, list[dict]] = {}
	for record in records:
		label = (record.get("payroll_period_label") or month.strftime("%B %Y")).strip()
		groups.setdefault(label, []).append(record)

	wb = Workbook()
	first = True
	for label, rows in groups.items():
		title = label.upper()
		sheet_name = "".join("_" if ch in '[]:*?/\\' else ch for ch in title).strip()[:31] or "VARIABLE"
		if first:
			ws = wb.active
			ws.title = sheet_name
			first = False
		else:
			ws = wb.create_sheet(sheet_name[:31])
		_write_variable_sheet(ws, rows, title, month, company or rows[0].get("company"))

	buffer = io.BytesIO()
	wb.save(buffer)
	buffer.seek(0)
	return buffer.getvalue()


def _write_variable_sheet(ws, records: list[dict], title: str, month, company: str | None) -> None:
	from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
	from openpyxl.utils import get_column_letter
	from openpyxl.drawing.image import Image as XLImage

	last_col = 1 + len(VARIABLE_COLUMNS)
	thin = Side(style="thin", color="000000")
	border = Border(left=thin, right=thin, top=thin, bottom=thin)
	header_fill = PatternFill("solid", fgColor="D9D9D9")
	sub_fill = PatternFill("solid", fgColor="BFBFBF")
	total_fill = PatternFill("solid", fgColor="FDE9D9")
	header_font = Font(bold=True, size=9)
	title_font = Font(bold=True, size=14)

	payroll_excel_upload = records[0].get("payroll_excel_upload") or get_payroll_excel_upload_for_month(
		company, month, "Variable"
	)
	ensure_payroll_sheet_layout(payroll_excel_upload, allow_sync=False)
	logo_path = get_company_logo_path(company, payroll_excel_upload)
	if not logo_path and company:
		logo_path = get_company_logo_path(company, get_payroll_excel_upload_for_month(company, month, "Staff Payroll"))
	if logo_path:
		try:
			img = XLImage(logo_path)
			img.height = 90
			img.width = 200
			ws.add_image(img, "A1")
			for r in range(1, 7):
				ws.row_dimensions[r].height = 18
		except Exception:
			frappe.log_error(title="Variable Excel Logo")

	title_row, h1, h2, h3, data_start = 7, 8, 9, 10, 11
	ws.merge_cells(start_row=title_row, start_column=2, end_row=title_row, end_column=last_col)
	title_cell = ws.cell(row=title_row, column=2, value=title)
	title_cell.font = title_font
	title_cell.alignment = Alignment(horizontal="center", vertical="center")

	rssb_cols = [
		idx
		for idx, (_field, label, _num) in enumerate(VARIABLE_COLUMNS, start=2)
		if label in _VARIABLE_RSSB
	]
	pension_cols = rssb_cols[:3]
	maternity_cols = rssb_cols[3:]

	def style_header(cell, fill=None):
		cell.font = header_font
		horizontal = _header_horizontal(cell.value)
		cell.alignment = Alignment(
			horizontal=horizontal,
			vertical="center",
			wrap_text=cell.value not in TEXT_HEADERS,
		)
		cell.border = border
		cell.fill = fill or header_fill

	ws.merge_cells(start_row=h1, start_column=1, end_row=h3, end_column=1)
	style_header(ws.cell(row=h1, column=1, value="S/N"))

	for col, (_field, label, _num) in enumerate(VARIABLE_COLUMNS, start=2):
		if col in rssb_cols:
			continue
		ws.merge_cells(start_row=h1, start_column=col, end_row=h3, end_column=col)
		style_header(ws.cell(row=h1, column=col, value=label))

	if rssb_cols:
		ws.merge_cells(start_row=h1, start_column=rssb_cols[0], end_row=h1, end_column=rssb_cols[-1])
		style_header(ws.cell(row=h1, column=rssb_cols[0], value="RSSB CONTRIBUTIONS"))
		ws.merge_cells(start_row=h2, start_column=pension_cols[0], end_row=h2, end_column=pension_cols[-1])
		style_header(ws.cell(row=h2, column=pension_cols[0], value="PENSION SCHEME + OH"), sub_fill)
		ws.merge_cells(start_row=h2, start_column=maternity_cols[0], end_row=h2, end_column=maternity_cols[-1])
		style_header(ws.cell(row=h2, column=maternity_cols[0], value="MATERNITY LEAVE BENEFITS"), sub_fill)
		for col in rssb_cols:
			label = VARIABLE_COLUMNS[col - 2][1]
			style_header(ws.cell(row=h3, column=col, value=label), sub_fill)

	ws.row_dimensions[h1].height = 22
	ws.row_dimensions[h3].height = 30

	for sn, record in enumerate(records, start=1):
		row_num = data_start + sn - 1
		cell = ws.cell(row=row_num, column=1, value=sn)
		cell.border = border
		cell.alignment = Alignment(horizontal="left", vertical="center")
		for col, (field, col_label, is_num) in enumerate(VARIABLE_COLUMNS, start=2):
			cell = ws.cell(row=row_num, column=col)
			cell.border = border
			formula = VARIABLE_FORMULAS.get(col)
			if formula:
				cell.value = formula.format(r=row_num)
			else:
				cell.value = _export_input_value(record, field, is_num)
			if is_num:
				cell.number_format = MONEY_FORMAT
				cell.alignment = Alignment(horizontal="right", vertical="center")
			else:
				cell.alignment = Alignment(horizontal="left", vertical="center")
	total_row = data_start + len(records)
	data_end = total_row - 1
	ws.merge_cells(start_row=total_row, start_column=2, end_row=total_row, end_column=6)
	label_cell = ws.cell(row=total_row, column=2, value="GRAND TOTAL")
	label_cell.font = Font(bold=True, size=9)
	label_cell.fill = total_fill
	label_cell.alignment = Alignment(horizontal="center")
	for col in range(1, last_col + 1):
		cell = ws.cell(row=total_row, column=col)
		cell.border = border
		cell.fill = total_fill
		cell.font = Font(bold=True, size=9)
		field, _label, is_num = (None, None, False)
		if col >= 2:
			field, _label, is_num = VARIABLE_COLUMNS[col - 2]
		if is_num and field not in ("account_number",):
			letter = get_column_letter(col)
			cell.value = f"=SUM({letter}{data_start}:{letter}{data_end})"
			cell.number_format = MONEY_FORMAT

	footer = _export_footer(company, month, payroll_excel_upload, payroll_sheet_type="Variable")
	_append_sheet_footer(ws, total_row, footer, last_col)

	ws.column_dimensions["A"].width = 6
	for col in range(2, last_col + 1):
		ws.column_dimensions[get_column_letter(col)].width = 16


def _export_footer(
	company: str | None,
	month,
	payroll_excel_upload: str | None,
	payroll_sheet_type: str = "Staff Payroll",
) -> dict:
	footer = get_payroll_sheet_footer(
		company,
		payroll_month=month,
		payroll_excel_upload=payroll_excel_upload,
		payroll_sheet_type=payroll_sheet_type,
	)
	if (
		payroll_sheet_type == "Lumpsum"
		and not (footer.get("signatures") or [])
		and company
	):
		staff_upload = get_payroll_excel_upload_for_month(company, month, "Staff Payroll")
		if staff_upload:
			staff_footer = get_payroll_sheet_footer(
				company, payroll_month=month, payroll_excel_upload=staff_upload
			)
			if staff_footer.get("signatures"):
				footer = staff_footer
	elif not (footer.get("signatures") or []) and company:
		staff_upload = get_payroll_excel_upload_for_month(company, month, "Staff Payroll")
		if staff_upload and staff_upload != payroll_excel_upload:
			staff_footer = get_payroll_sheet_footer(
				company, payroll_month=month, payroll_excel_upload=staff_upload
			)
			if staff_footer.get("signatures"):
				footer = staff_footer
	return footer


def _append_sheet_footer(ws, row_num: int, footer: dict, last_col: int) -> int:
	from openpyxl.styles import Font

	date_line = (footer or {}).get("date_line") or ""
	signatures = (footer or {}).get("signatures") or []
	row_num += 2
	if date_line:
		ws.merge_cells(start_row=row_num, start_column=2, end_row=row_num, end_column=last_col)
		ws.cell(row=row_num, column=2, value=date_line).font = Font(size=10)
		row_num += 2
	if signatures:
		sig_cols = [2, max(2, last_col // 3), max(2, (2 * last_col) // 3)]
		for idx, sig in enumerate(signatures[:3]):
			col = sig_cols[idx] if idx < len(sig_cols) else 2 + idx * 8
			cell = ws.cell(row=row_num, column=col, value=sig.get("heading") or "")
			cell.font = Font(bold=True, size=9)
			ws.cell(row=row_num + 1, column=col, value=sig.get("name") or "").font = Font(bold=True, size=9)
			ws.cell(row=row_num + 2, column=col, value=sig.get("title") or "").font = Font(size=9)
		row_num += 3
	return row_num


def _fetch_records(month, company: str | None, payroll_sheet_type: str | None = None):
	filters: dict = {"docstatus": 1, "payroll_month": month}
	if company:
		filters["company"] = company
	if payroll_sheet_type and payroll_sheet_type not in ("All", ""):
		filters["payroll_sheet_type"] = payroll_sheet_type
	col_source = LUMPSUM_DATA_COLUMNS if payroll_sheet_type == "Lumpsum" else DATA_COLUMNS
	fields = list({col[0] for col in col_source if col[0]})
	fields.append("payroll_period_label")
	fields.append("company")
	return frappe.get_all(
		"Imported Payroll Record",
		filters=filters,
		fields=fields,
		order_by="employee_id_number asc",
	)


def _sum_numeric_columns_for(
	records: list[dict], columns: list[tuple[str | None, str, bool]]
) -> dict[int, float]:
	totals: dict[int, float] = {}
	for cidx, (field, _label, is_num) in enumerate(columns, start=2):
		if not is_num or not field:
			continue
		total = 0.0
		for record in records:
			try:
				total += float(record.get(field) or 0)
			except (TypeError, ValueError):
				pass
		totals[cidx] = total
	return totals


def _export_input_value(record: dict, field: str | None, is_num: bool):
	if not field:
		return None
	val = record.get(field)
	if field == "date_of_joining" and val:
		return getdate(val).strftime("%d-%m-%Y")
	if is_num:
		return round(float(val or 0), 2)
	return val if val not in ("", None) else None


def _write_total_row(
	ws, row_num, label, totals, border, font, columns=None, sum_start: int | None = None, sum_end: int | None = None
):
	from openpyxl.styles import PatternFill
	from openpyxl.utils import get_column_letter

	columns = columns or DATA_COLUMNS
	header_fill = PatternFill("solid", fgColor="FDE9D9")
	yellow_fill = PatternFill("solid", fgColor="FFF2CC")
	green_fill = PatternFill("solid", fgColor="C6E0B4")
	ws.cell(row=row_num, column=1, value=label).font = font
	ws.cell(row=row_num, column=1).border = border
	for cidx, (field, col_label, is_num) in enumerate(columns, start=2):
		cell = ws.cell(row=row_num, column=cidx)
		cell.border = border
		cell.font = font
		if is_num and field not in ("account_number", "compulsory_saving_account"):
			if sum_start and sum_end:
				letter = get_column_letter(cidx)
				cell.value = f"=SUM({letter}{sum_start}:{letter}{sum_end})"
			elif totals and cidx in totals:
				cell.value = round(totals[cidx], 2)
			cell.number_format = MONEY_FORMAT
		if col_label in YELLOW_HEADERS:
			cell.fill = yellow_fill
		elif col_label in GREEN_HEADERS:
			cell.fill = green_fill
		else:
			cell.fill = header_fill
