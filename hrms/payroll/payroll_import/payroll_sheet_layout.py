# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

from __future__ import annotations

import json
import os
import re
from datetime import date, timedelta
from urllib.parse import quote

import frappe
from frappe.utils import get_url, getdate


def _file_url_to_path(file_url: str | None) -> str | None:
	if not file_url:
		return None
	try:
		from frappe.utils.file_manager import get_file_path

		path = get_file_path(file_url)
		if path and os.path.exists(path):
			return path
	except Exception:
		pass
	try:
		file_name = frappe.db.get_value("File", {"file_url": file_url}, "name")
		if file_name:
			path = frappe.get_doc("File", file_name).get_full_path()
			if path and os.path.exists(path):
				return path
	except Exception:
		pass
	return None


def _file_url_to_public_url(file_url: str | None) -> str | None:
	"""Root-relative URL so the logo loads on the host the desk is using."""
	if not file_url:
		return None
	path = file_url
	if path.startswith("http://") or path.startswith("https://"):
		from urllib.parse import urlsplit

		parsed = urlsplit(path)
		path = parsed.path or "/"
		if parsed.query:
			path = f"{path}?{parsed.query}"
	if not path.startswith("/"):
		path = f"/{path}"
	return "/".join(quote(part) for part in path.split("/"))


def _company_attach_fieldnames() -> list[str]:
	meta = frappe.get_meta("Company")
	return [f for f in ("company_logo", "logo") if meta.has_field(f)]


def _letter_head_logo_file_url(company: str) -> str | None:
	if not frappe.db.table_exists("tabLetter Head"):
		return None
	letter_head = frappe.db.get_value("Company", company, "default_letter_head")
	if not letter_head:
		return None
	lh_meta = frappe.get_meta("Letter Head")
	for fieldname in ("image", "logo", "letter_head_image"):
		if lh_meta.has_field(fieldname):
			file_url = frappe.db.get_value("Letter Head", letter_head, fieldname)
			if file_url:
				return file_url
	return None


BUNDLED_LOGO_FILES = ("muganga_sacco_logo.png", "company_payroll_logo.png")


def _bundled_logo_path() -> str | None:
	try:
		import hrms

		base = os.path.join(os.path.dirname(hrms.__file__), "public", "images")
		for filename in BUNDLED_LOGO_FILES:
			path = os.path.join(base, filename)
			if os.path.exists(path):
				return path
	except Exception:
		pass
	return None


def _bundled_logo_url() -> str | None:
	path = _bundled_logo_path()
	if not path:
		return None
	return f"/assets/hrms/images/{os.path.basename(path)}"


def _upload_logo_file_url(payroll_excel_upload: str | None) -> str | None:
	if not payroll_excel_upload:
		return None
	meta = frappe.get_meta("Payroll Excel Upload")
	if not meta.has_field("payroll_sheet_logo"):
		return None
	return frappe.db.get_value("Payroll Excel Upload", payroll_excel_upload, "payroll_sheet_logo")


def _company_logo_file_url(company: str | None) -> str | None:
	if not company:
		return None
	for fieldname in _company_attach_fieldnames():
		file_url = frappe.db.get_value("Company", company, fieldname)
		if file_url and _logo_file_exists(file_url):
			return file_url
	letter = _letter_head_logo_file_url(company)
	if letter and _logo_file_exists(letter):
		return letter
	return None


def _logo_file_exists(file_url: str | None) -> bool:
	if not file_url:
		return False
	if str(file_url).startswith("/assets/") or str(file_url).startswith("http"):
		return True
	return bool(_file_url_to_path(file_url))


def _latest_excel_sheet_logo(company: str | None) -> str | None:
	"""Reuse the Muganga logo captured from a previous Excel payroll import."""
	if not company:
		return None
	meta = frappe.get_meta("Payroll Excel Upload")
	if not meta.has_field("payroll_sheet_logo"):
		return None
	rows = frappe.get_all(
		"Payroll Excel Upload",
		filters={"company": company, "payroll_sheet_logo": ["is", "set"]},
		fields=["payroll_sheet_logo"],
		order_by="modified desc",
		limit=1,
		ignore_permissions=True,
	)
	return rows[0].payroll_sheet_logo if rows else None


def _payroll_settings_logo() -> str | None:
	if not frappe.db.exists("DocType", "Payroll Settings"):
		return None
	meta = frappe.get_meta("Payroll Settings")
	if not meta.has_field("payroll_logo"):
		return None
	return frappe.db.get_single_value("Payroll Settings", "payroll_logo")


def resolve_payroll_logo_file_url(
	company: str | None, payroll_excel_upload: str | None = None
) -> str | None:
	"""Logo order: Payroll Settings → Company → letter head. Excel is only a fallback."""
	settings_logo = _payroll_settings_logo()
	if _logo_file_exists(settings_logo):
		return settings_logo
	company_logo = _company_logo_file_url(company)
	if _logo_file_exists(company_logo):
		return company_logo
	upload_logo = _upload_logo_file_url(payroll_excel_upload)
	if _logo_file_exists(upload_logo):
		return upload_logo
	sheet_logo = _latest_excel_sheet_logo(company)
	if _logo_file_exists(sheet_logo):
		return sheet_logo
	return None


def get_company_logo_url(company: str | None, payroll_excel_upload: str | None = None) -> str | None:
	file_url = resolve_payroll_logo_file_url(company, payroll_excel_upload)
	if file_url:
		return _file_url_to_public_url(file_url)
	return _bundled_logo_url()


def get_company_logo_path(company: str | None, payroll_excel_upload: str | None = None) -> str | None:
	file_url = resolve_payroll_logo_file_url(company, payroll_excel_upload)
	if file_url and not str(file_url).startswith("/assets/"):
		path = _file_url_to_path(file_url)
		if path:
			return path
	return _bundled_logo_path()


def get_payroll_excel_upload_for_month(
	company: str | None,
	payroll_month,
	payroll_sheet_type: str | None = None,
) -> str | None:
	from hrms.payroll.payroll_import.payroll_month_utils import normalize_payroll_month

	if not company or not payroll_month:
		return None
	month = normalize_payroll_month(payroll_month)
	if not month:
		return None
	filters: dict = {"company": company, "payroll_month": month, "status": "Imported"}
	if payroll_sheet_type and payroll_sheet_type not in ("All", ""):
		filters["payroll_sheet_type"] = payroll_sheet_type
	rows = frappe.get_all(
		"Payroll Excel Upload",
		filters=filters,
		fields=["name"],
		order_by="modified desc",
		limit=1,
	)
	return rows[0].name if rows else None


def _load_footer_from_upload(payroll_excel_upload: str | None) -> dict | None:
	if not payroll_excel_upload:
		return None
	meta = frappe.get_meta("Payroll Excel Upload")
	if not meta.has_field("payroll_sheet_footer"):
		return None
	raw = frappe.db.get_value("Payroll Excel Upload", payroll_excel_upload, "payroll_sheet_footer")
	if not raw:
		return None
	if isinstance(raw, dict):
		return raw
	try:
		return json.loads(raw)
	except (TypeError, ValueError):
		return None


def _normalize_footer(footer: dict | None) -> dict | None:
	if not footer:
		return None
	date_line = (footer.get("date_line") or "").strip()
	signatures = footer.get("signatures") or []
	clean_sigs = []
	for sig in signatures:
		if not isinstance(sig, dict):
			continue
		name = (sig.get("name") or "").strip()
		title = (sig.get("title") or "").strip()
		heading = (sig.get("heading") or "").strip()
		if not heading and not name and not title:
			continue
		if heading and not heading.endswith(":"):
			heading = f"{heading}:"
		clean_sigs.append({"heading": heading, "name": name, "title": title})
	if not date_line and not clean_sigs:
		return None
	place = footer.get("place")
	if not place and date_line:
		match = re.match(r"Done at\s+(.+?),\s*on\s+", date_line, re.I)
		if match:
			place = match.group(1).strip()
	return {"date_line": date_line, "place": place, "signatures": clean_sigs}


def previous_working_payment_date(year: int, month: int, holidays: set[date] | None = None) -> date:
	"""Pay day is the 25th. If that day is a weekend or a holiday, use the working day before it."""
	closed = holidays or set()
	candidate = date(year, month, 25)
	while candidate.weekday() >= 5 or candidate in closed:
		candidate -= timedelta(days=1)
	return candidate


def _holiday_list_covers(holiday_list: str | None, pay_on: date) -> bool:
	if not holiday_list or not frappe.db.exists("Holiday List", holiday_list):
		return False
	dates = frappe.db.get_value("Holiday List", holiday_list, ["from_date", "to_date"], as_dict=True)
	if not dates or not dates.from_date or not dates.to_date:
		return False
	return getdate(dates.from_date) <= pay_on <= getdate(dates.to_date)


def _holiday_list_for_payday(company: str | None, pay_on: date) -> str | None:
	"""Company default if it covers the payday, otherwise the Holiday List staff are on."""
	if company and frappe.db.exists("DocType", "Company"):
		company_list = frappe.db.get_value("Company", company, "default_holiday_list")
		if _holiday_list_covers(company_list, pay_on):
			return company_list
	if not frappe.db.exists("DocType", "Holiday List"):
		return None
	covering = frappe.get_all(
		"Holiday List",
		filters={"from_date": ["<=", pay_on], "to_date": [">=", pay_on]},
		pluck="name",
	)
	if not covering:
		return None
	if len(covering) == 1:
		return covering[0]
	if frappe.db.exists("DocType", "Employee") and frappe.db.has_column("Employee", "holiday_list"):
		rows = frappe.db.sql(
			"""
			select holiday_list, count(*) as n
			from `tabEmployee`
			where holiday_list in %(lists)s
			group by holiday_list
			order by n desc
			limit 1
			""",
			{"lists": covering},
		)
		if rows and rows[0][0]:
			return rows[0][0]
	return covering[0]


def _company_holiday_dates(company: str | None, pay_on: date) -> set[date]:
	holiday_list = _holiday_list_for_payday(company, pay_on)
	if not holiday_list:
		return set()
	start = pay_on - timedelta(days=21)
	rows = frappe.get_all(
		"Holiday",
		filters={"parent": holiday_list, "holiday_date": ["between", [start, pay_on]]},
		pluck="holiday_date",
	)
	return {getdate(row) for row in rows}


def payroll_month_footer_date(payroll_month, company: str | None = None) -> date:
	month = getdate(payroll_month)
	pay_on = date(month.year, month.month, 25)
	return previous_working_payment_date(month.year, month.month, _company_holiday_dates(company, pay_on))


def get_payroll_sheet_footer(
	company: str | None = None,
	on_date: date | None = None,
	payroll_month=None,
	payroll_excel_upload: str | None = None,
	payroll_sheet_type: str | None = None,
) -> dict:
	if not payroll_excel_upload and company and payroll_month:
		payroll_excel_upload = get_payroll_excel_upload_for_month(
			company, payroll_month, payroll_sheet_type
		)

	stored = _normalize_footer(_load_footer_from_upload(payroll_excel_upload))
	place = (stored or {}).get("place") or "Kigali"
	if payroll_month:
		on_date = payroll_month_footer_date(payroll_month, company)
	on_date = on_date or date.today()
	date_line = f"Done at {place}, on {on_date.strftime('%d/%m/%Y')}"
	if stored:
		stored["date_line"] = date_line
		stored["place"] = place
		stored["company"] = company
		stored["source"] = "excel_import"
		return stored

	return {
		"date_line": date_line,
		"place": place,
		"signatures": [],
		"company": company,
		"source": "fallback",
	}


def get_payroll_sheet_header(
	company: str | None,
	period_label: str,
	payroll_excel_upload: str | None = None,
	payroll_sheet_type: str | None = "Staff Payroll",
) -> dict:
	logo_url = get_company_logo_url(company, payroll_excel_upload)
	if not logo_url and company:
		sheet_logo = _latest_excel_sheet_logo(company)
		if sheet_logo:
			logo_url = _file_url_to_public_url(sheet_logo)
	period_upper = (period_label or "").upper()
	if payroll_sheet_type == "Lumpsum":
		title = f"LUMPSUM PAYROLL {period_upper}" if period_upper else "LUMPSUM PAYROLL"
	elif payroll_sheet_type == "Variable":
		title = period_upper or "VARIABLE PAY"
	else:
		title = f"STAFF PAYROLL {period_upper}" if period_upper else "STAFF PAYROLL"
	return {
		"title": title,
		"company": company,
		"company_name": frappe.db.get_value("Company", company, "name") if company else None,
		"logo_url": logo_url,
		"logo_missing": not bool(logo_url),
		"logo_hint": _logo_setup_hint(company) if not logo_url else None,
		"payroll_excel_upload": payroll_excel_upload,
	}


def _logo_setup_hint(company: str | None) -> str:
	return frappe._(
		"Set Payroll sheet logo in Payroll Settings, or Company Logo on {0}."
	).format(company or "Company")


def _normalize_image_extension(ext: str) -> str:
	"""Map openpyxl image formats to extensions allowed by System Settings (e.g. JPG not JPEG)."""
	ext = (ext or ".png").lower().strip()
	if not ext.startswith("."):
		ext = f".{ext}"
	if ext in (".jpeg", ".jpe"):
		return ".jpg"
	return ext


def extract_first_image_from_workbook(file_path: str) -> tuple[bytes, str] | None:
	if not file_path or not os.path.exists(file_path):
		return None
	try:
		from openpyxl import load_workbook
	except ImportError:
		return None
	try:
		wb = load_workbook(file_path, data_only=True)
		ws = wb.active
		images = getattr(ws, "_images", None) or []
		if not images:
			wb.close()
			return None
		image = images[0]
		data = image._data() if hasattr(image, "_data") else None
		wb.close()
		if not data:
			return None
		ext = ".png"
		if hasattr(image, "format") and image.format:
			ext = f".{str(image.format).lower()}"
			if not ext.startswith("."):
				ext = f".{ext}"
		ext = _normalize_image_extension(ext)
		return data, ext
	except Exception:
		frappe.log_error(title="Extract payroll Excel logo")
		return None


def _write_logo_bytes(file_url: str, data: bytes) -> None:
	"""Put logo bytes back when a File row exists but the image was removed from disk."""
	name = os.path.basename(file_url.split("?", 1)[0])
	if not name or name in (".", ".."):
		return
	folder = frappe.get_site_path("public", "files")
	os.makedirs(folder, exist_ok=True)
	with open(os.path.join(folder, name), "wb") as handle:
		handle.write(data)


def save_payroll_sheet_logo_from_excel(file_path: str, payroll_excel_upload: str) -> str | None:
	meta = frappe.get_meta("Payroll Excel Upload")
	if not meta.has_field("payroll_sheet_logo"):
		return None
	extracted = extract_first_image_from_workbook(file_path)
	if not extracted:
		return None
	data, ext = extracted
	from frappe.utils.file_manager import get_content_hash, get_file_data_from_hash, save_file

	file_url = None
	existing = get_file_data_from_hash(get_content_hash(data), is_private=0)
	if existing and existing.get("file_url"):
		file_url = existing["file_url"]
		if not _file_url_to_path(file_url):
			_write_logo_bytes(file_url, data)
	else:
		filename = f"payroll-sheet-logo-{frappe.scrub(payroll_excel_upload)}{ext}"
		try:
			file_doc = save_file(
				filename,
				data,
				"Payroll Excel Upload",
				payroll_excel_upload,
				is_private=0,
			)
			file_url = file_doc.file_url
		except Exception:
			frappe.log_error(title="Save payroll sheet logo from Excel")
			return None
		if file_url and not _file_url_to_path(file_url):
			_write_logo_bytes(file_url, data)
	if not file_url:
		return None
	frappe.db.set_value(
		"Payroll Excel Upload",
		payroll_excel_upload,
		"payroll_sheet_logo",
		file_url,
		update_modified=False,
	)
	return file_url


def _set_payroll_excel_upload_layout_fields(
	payroll_excel_upload: str,
	*,
	period_label: str | None = None,
	footer: dict | None = None,
) -> None:
	"""Write layout fields without Document.save() (avoids timestamp conflicts)."""
	values: dict = {}
	if period_label:
		values["payroll_period_label"] = period_label
	if footer is not None:
		values["payroll_sheet_footer"] = footer if isinstance(footer, str) else json.dumps(footer)
	if not values:
		return
	frappe.db.set_value(
		"Payroll Excel Upload",
		payroll_excel_upload,
		values,
		update_modified=False,
	)


def sync_payroll_sheet_layout_from_upload(payroll_excel_upload: str) -> bool:
	"""Parse attached workbook and store sheet logo + footer on Payroll Excel Upload."""
	if not payroll_excel_upload:
		return False
	row = frappe.db.get_value(
		"Payroll Excel Upload",
		payroll_excel_upload,
		["payroll_file", "payroll_period_label", "company"],
		as_dict=True,
	)
	if not row or not row.payroll_file:
		return False
	file_path = frappe.get_doc("File", {"file_url": row.payroll_file}).get_full_path()
	if not file_path or not os.path.exists(file_path):
		return False

	from hrms.payroll.payroll_import.payroll_excel_parser import parse_payroll_excel

	try:
		parsed = parse_payroll_excel(file_path)
	except Exception:
		frappe.log_error(title="Refresh payroll sheet layout")
		return False

	save_payroll_sheet_logo_from_excel(file_path, payroll_excel_upload)
	sheet_title = (parsed.get("sheet_title") or "").strip()
	current_label = (row.payroll_period_label or "").strip()
	period_label = sheet_title if sheet_title and len(sheet_title) > len(current_label) else None
	footer = parsed.get("sheet_footer")
	if period_label or footer:
		_set_payroll_excel_upload_layout_fields(
			payroll_excel_upload, period_label=period_label, footer=footer
		)
	if row.company:
		sync_company_logo_from_payroll_excel(file_path, row.company)
	frappe.db.commit()
	return True


def ensure_payroll_sheet_layout(payroll_excel_upload: str | None, *, allow_sync: bool = True) -> None:
	"""Optionally backfill logo/footer from Excel. Disabled during dashboard reads by default."""
	if not payroll_excel_upload or not allow_sync:
		return
	meta = frappe.get_meta("Payroll Excel Upload")
	if not meta.has_field("payroll_sheet_footer"):
		return
	row = frappe.db.get_value(
		"Payroll Excel Upload",
		payroll_excel_upload,
		["payroll_sheet_logo", "payroll_sheet_footer"],
		as_dict=True,
	)
	if row and row.payroll_sheet_logo and row.payroll_sheet_footer:
		return
	lock_key = f"payroll_sheet_layout_sync:{payroll_excel_upload}"
	if frappe.cache().get_value(lock_key):
		return
	frappe.cache().set_value(lock_key, 1, expires_in_sec=120)
	try:
		sync_payroll_sheet_layout_from_upload(payroll_excel_upload)
	finally:
		frappe.cache().delete_value(lock_key)


def sync_company_logo_from_payroll_excel(file_path: str, company: str | None) -> bool:
	"""Copy workbook logo to Company when Company Logo is still empty."""
	if not company:
		return False
	meta = frappe.get_meta("Company")
	if not meta.has_field("company_logo"):
		return False
	if frappe.db.get_value("Company", company, "company_logo"):
		return False
	extracted = extract_first_image_from_workbook(file_path)
	if not extracted:
		return False
	data, ext = extracted
	from frappe.utils.file_manager import save_file

	filename = f"payroll-logo-{frappe.scrub(company)}{ext}"
	try:
		file_doc = save_file(filename, data, "Company", company, is_private=0)
	except Exception:
		frappe.log_error(title="Save company logo from payroll Excel")
		return False
	frappe.db.set_value("Company", company, "company_logo", file_doc.file_url, update_modified=True)
	return True
