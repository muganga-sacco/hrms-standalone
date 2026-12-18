# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""Statutory figures matching Muganga Staff / Lumpsum / Variable Excel files."""

from __future__ import annotations

import re
from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

# "Ag. Director of IT" is paid as "Director of IT".
_ACTING_TITLE = re.compile(r"^(?:acting\s+|ag\.\s*|ag\s+)", re.IGNORECASE)

DEFAULT_RATES = {
	"pension_rate": Decimal("0.06"),
	"oh_rate": Decimal("0.02"),
	"maternity_rate": Decimal("0.003"),
	"cbhi_rate": Decimal("0.005"),
	"flat_paye_rate": Decimal("0.30"),
	"brd_rate": Decimal("0.08"),
	"compulsory_rate": Decimal("0.05"),
}

# Rwanda PAYE (matches STAFF PAYROLL OCTOBER 2026 sample).
STAFF_PAYE_BANDS = (
	(Decimal("60000"), Decimal("0")),
	(Decimal("40000"), Decimal("0.10")),
	(Decimal("100000"), Decimal("0.20")),
	(None, Decimal("0.30")),
)


def _d(val) -> Decimal:
	if val is None or val == "":
		return Decimal("0")
	if isinstance(val, Decimal):
		return val
	return Decimal(str(val))


def round_rwf(val) -> int:
	return int(_d(val).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def position_paid_as(designation: str | None) -> str:
	"""Drop a leading Ag. or Acting. The salary belongs to the real position."""
	text = (designation or "").strip()
	rest = _ACTING_TITLE.sub("", text).strip()
	return rest or text


def acting_sheet_title(designation: str | None) -> str | None:
	"""The sheet shows Ag. before the title. Pay still uses the real position."""
	real = position_paid_as(designation)
	if not real:
		return None
	return f"Ag. {real}"


def staff_basic_for_month(
	own_basic,
	year: int,
	month: int,
	date_of_joining=None,
	relieving_date=None,
	acting=None,
) -> tuple[Decimal, str | None]:
	"""Basic for a 30-day payroll month. See pay_components_for_month."""
	paid = pay_components_for_month(
		{"basic": own_basic},
		year,
		month,
		date_of_joining=date_of_joining,
		relieving_date=relieving_date,
		acting=acting,
	)
	return paid["basic"], paid["position"]


def pay_components_for_month(
	own: dict,
	year: int,
	month: int,
	date_of_joining=None,
	relieving_date=None,
	acting=None,
) -> dict:
	"""Pay for a 30-day month, split by the days actually worked.

	Each worked day adds that day's amount, and the total is divided by 30.
	A day before joining or after relieving adds nothing, so basic, allowances,
	and lumpsum all follow the days worked.

	The first 30 pay days of an acting appointment stay on his own amounts.
	Every payroll month has 30 pay days, including a month that has 31 calendar
	days. From pay day 31, a day still inside the appointment uses the acting
	position's amount. When the appointment ends, later days return to his own amounts.
	"""
	joining = _as_date(date_of_joining)
	relieving = _as_date(relieving_date)
	periods = _acting_periods(acting)
	keys = list(own)
	totals = {key: Decimal("0") for key in keys}
	paid_days = 0
	acting_pay_days = 0
	acting_position = None
	for slot_index, slot in enumerate(_pay_slots(year, month), start=1):
		if joining and slot < joining:
			continue
		if relieving and slot > relieving:
			continue
		paid_days += 1
		period = _acting_on(slot, periods)
		use_acting = bool(period) and _appointment_day(slot, period, slot_index) > 30
		if use_acting:
			acting_pay_days += 1
			acting_position = period["position"]
		for key in keys:
			if use_acting and key in period:
				totals[key] += period[key]
			else:
				totals[key] += _d(own.get(key))
	paid = {
		key: (totals[key] / Decimal("30")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
		for key in keys
	}
	paid["position"] = (
		acting_sheet_title(acting_position) if paid_days and acting_pay_days == paid_days else None
	)
	return paid


def _pay_slots(year: int, month: int) -> list[date]:
	"""Thirty pay days. A short calendar month repeats its last day."""
	last = monthrange(year, month)[1]
	return [date(year, month, min(day, last)) for day in range(1, 31)]


def _acting_periods(acting) -> list[dict]:
	periods = []
	for row in acting or []:
		start = _as_date(row.get("from_date"))
		if not start:
			continue
		period = {
			"from_date": start,
			"to_date": _as_date(row.get("to_date")),
			"position": (row.get("position") or "").strip() or None,
		}
		for key, names in _ACTING_AMOUNT_KEYS:
			for name in names:
				if name in row and row.get(name) is not None:
					period[key] = _d(row.get(name))
					break
		periods.append(period)
	return periods


_ACTING_AMOUNT_KEYS = (
	("basic", ("basic", "basic_salary")),
	("transport", ("transport", "transport_allowance")),
	("itc", ("itc", "itc_allowance")),
	("ict", ("ict", "ict_allowance")),
	("lumpsum", ("lumpsum", "lumpsum_amount")),
)


def _appointment_day(slot: date, period: dict, slot_index: int) -> int:
	"""Pay day 1 is the first pay slot on or after the start. Day 31 uses the acting amounts.

	Each month contributes 30 pay days. A 31-day month does not add a 31st pay day,
	and a short month still fills 30 by repeating its last day.
	"""
	start = period["from_date"]
	if slot < start:
		return 0
	start_index = _first_pay_slot_index(start)
	if slot.year == start.year and slot.month == start.month:
		if start_index is None or slot_index < start_index:
			return 0
		return slot_index - start_index + 1
	months_after = (slot.year - start.year) * 12 + (slot.month - start.month)
	if start_index is None:
		passed = (months_after - 1) * 30
	else:
		passed = (30 - start_index + 1) + (months_after - 1) * 30
	return passed + slot_index


def _first_pay_slot_index(start: date) -> int | None:
	"""Index 1–30 of the first pay day on or after the start date. None if this month has none."""
	last = monthrange(start.year, start.month)[1]
	for index in range(1, 31):
		if date(start.year, start.month, min(index, last)) >= start:
			return index
	return None


def _acting_on(slot: date, periods: list[dict]) -> dict | None:
	covering = [period for period in periods if _covers(slot, period)]
	if not covering:
		return None
	return max(covering, key=lambda period: period["from_date"])


def _covers(slot: date, period: dict) -> bool:
	if slot < period["from_date"]:
		return False
	return not period["to_date"] or slot <= period["to_date"]


def _as_date(val):
	if not val:
		return None
	if isinstance(val, date):
		return val
	text = str(val)[:10]
	year, month, day = text.split("-")
	return date(int(year), int(month), int(day))


# Net salary bands for MUGANGA SACCO SOCIAL FUND (staff payroll).
SACCO_SOCIAL_FUND_BANDS = (
	(Decimal("300000"), Decimal("1000")),
	(Decimal("500000"), Decimal("2000")),
	(Decimal("700000"), Decimal("3000")),
	(Decimal("1000000"), Decimal("4000")),
	(None, Decimal("5000")),
)


def sacco_social_fund(net_salary) -> Decimal:
	amount = _d(net_salary)
	if amount <= 0:
		return Decimal("0")
	for ceiling, contribution in SACCO_SOCIAL_FUND_BANDS:
		if ceiling is None or amount <= ceiling:
			return contribution
	return Decimal("0")


def staff_amounts_from_net(record: dict) -> dict:
	"""Social fund follows the net salary already on the row. Net paid and take home follow that fund."""
	net = _d(record.get("net_salary"))
	sacco = sacco_social_fund(net)
	other = (
		sacco
		+ _d(record.get("rpf"))
		+ _d(record.get("brd_loan"))
		+ _d(record.get("sport_subscription"))
		+ _d(record.get("insurance_sanlam"))
		+ _d(record.get("insurance_prime"))
	)
	net_paid = net - other
	compulsory = net_paid * _rates()["compulsory_rate"]
	return {
		"muganga_sacco_social_fund": _flt(sacco),
		"net_paid": _flt(net_paid),
		"compulsory_saving": _flt(compulsory),
		"take_home": _flt(net_paid - compulsory),
	}


def staff_paye(gross) -> Decimal:
	remaining = _d(gross)
	if remaining <= 0:
		return Decimal("0")
	tax = Decimal("0")
	for width, rate in STAFF_PAYE_BANDS:
		if remaining <= 0:
			break
		if width is None:
			slice_amt = remaining
		else:
			slice_amt = min(remaining, width)
		tax += slice_amt * rate
		remaining -= slice_amt
	return tax


def _rates() -> dict[str, Decimal]:
	rates = dict(DEFAULT_RATES)
	try:
		import frappe

		if getattr(frappe.local, "db", None) and frappe.db:
			doc = frappe.get_cached_doc("Payroll Settings")
			mapping = {
				"muganga_pension_rate": "pension_rate",
				"muganga_oh_rate": "oh_rate",
				"muganga_maternity_rate": "maternity_rate",
				"muganga_cbhi_rate": "cbhi_rate",
				"muganga_flat_paye_rate": "flat_paye_rate",
				"muganga_brd_rate": "brd_rate",
				"muganga_compulsory_rate": "compulsory_rate",
			}
			for field, key in mapping.items():
				if not doc.meta.has_field(field):
					continue
				raw = doc.get(field)
				if raw in (None, ""):
					continue
				pct = _d(raw)
				if pct <= 0:
					continue
				rates[key] = pct / Decimal("100")
	except Exception:
		pass
	return rates


def calculate_staff(package: dict) -> dict:
	"""Staff Excel: PAYE bands, pension on gross, OH/maternity on gross − transport, CBHI, other."""
	rates = _rates()
	basic = _d(package.get("basic_salary"))
	transport = _d(package.get("transport_allowance"))
	itc = _d(package.get("itc_allowance"))
	ict = _d(package.get("ict_allowance"))
	gross = basic + transport + itc + ict
	rssb_base = gross - transport
	if rssb_base < 0:
		rssb_base = Decimal("0")

	paye = staff_paye(gross)
	pension = gross * rates["pension_rate"]
	oh = rssb_base * rates["oh_rate"]
	maternity = rssb_base * rates["maternity_rate"]
	net_before_cbhi = gross - paye - pension - maternity
	cbhi = net_before_cbhi * rates["cbhi_rate"]
	net_salary = net_before_cbhi - cbhi

	sacco = sacco_social_fund(net_salary)
	rpf = _d(package.get("rpf"))
	if package.get("has_brd_loan"):
		brd = gross * rates["brd_rate"]
	else:
		brd = _d(package.get("brd_loan"))
	sport = _d(package.get("sport_subscription"))
	sanlam = _d(package.get("insurance_sanlam"))
	prime = _d(package.get("insurance_prime"))
	other = sacco + rpf + brd + sport + sanlam + prime
	net_paid = net_salary - other
	compulsory = net_paid * rates["compulsory_rate"]
	take_home = net_paid - compulsory
	total_deductions = paye + pension + maternity + cbhi + other

	return _result(
		basic=basic,
		transport=transport,
		itc=itc,
		ict=ict,
		gross=gross,
		gross_bonus=Decimal("0"),
		paye=paye,
		pension=pension,
		oh=oh,
		maternity=maternity,
		net_before_cbhi=net_before_cbhi,
		cbhi=cbhi,
		net_salary=net_salary,
		other=other,
		total_deductions=total_deductions,
		net_paid=net_paid,
		compulsory=compulsory,
		take_home=take_home,
		sacco=sacco,
		rpf=rpf,
		brd=brd,
		sport=sport,
		sanlam=sanlam,
		prime=prime,
	)


def calculate_lumpsum(gross_lumpsum) -> dict:
	"""Lumpsum Excel: PAYE 30% + pension 6%/6% only. No OH, maternity, CBHI, or other."""
	rates = _rates()
	gross = _d(gross_lumpsum)
	paye = gross * rates["flat_paye_rate"]
	pension = gross * rates["pension_rate"]
	net_salary = gross - paye - pension
	return _result(
		basic=Decimal("0"),
		transport=Decimal("0"),
		itc=Decimal("0"),
		ict=Decimal("0"),
		gross=gross,
		gross_bonus=Decimal("0"),
		paye=paye,
		pension=pension,
		oh=Decimal("0"),
		maternity=Decimal("0"),
		net_before_cbhi=net_salary,
		cbhi=Decimal("0"),
		net_salary=net_salary,
		other=Decimal("0"),
		total_deductions=paye + pension,
		net_paid=net_salary,
		compulsory=Decimal("0"),
		take_home=net_salary,
		sacco=Decimal("0"),
		rpf=Decimal("0"),
		brd=Decimal("0"),
		sport=Decimal("0"),
		sanlam=Decimal("0"),
		prime=Decimal("0"),
	)


def calculate_variable(amount, basic_salary=None) -> dict:
	"""Variable Excel: gross bonus is the pay base. Basic salary is the payroll basic, shown separately."""
	rates = _rates()
	gross = _d(amount)
	basic = gross if basic_salary in (None, "") else _d(basic_salary)
	paye = gross * rates["flat_paye_rate"]
	pension = gross * rates["pension_rate"]
	oh = gross * rates["oh_rate"]
	maternity = gross * rates["maternity_rate"]
	net_before_cbhi = gross - paye - pension - maternity
	cbhi = net_before_cbhi * rates["cbhi_rate"]
	net_salary = net_before_cbhi - cbhi
	total_deductions = paye + pension + maternity + cbhi
	return _result(
		basic=basic,
		transport=Decimal("0"),
		itc=Decimal("0"),
		ict=Decimal("0"),
		gross=gross,
		gross_bonus=gross,
		paye=paye,
		pension=pension,
		oh=oh,
		maternity=maternity,
		net_before_cbhi=net_before_cbhi,
		cbhi=cbhi,
		net_salary=net_salary,
		other=Decimal("0"),
		total_deductions=total_deductions,
		net_paid=net_salary,
		compulsory=Decimal("0"),
		take_home=net_salary,
		sacco=Decimal("0"),
		rpf=Decimal("0"),
		brd=Decimal("0"),
		sport=Decimal("0"),
		sanlam=Decimal("0"),
		prime=Decimal("0"),
	)


def _flt(val: Decimal) -> float:
	"""Keep cents. The sheet and Excel display round to a whole number; the cell still holds this value."""
	return float(_d(val).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _result(**kw) -> dict:
	return {
		"basic_salary": _flt(kw["basic"]),
		"transport_allowance": _flt(kw["transport"]),
		"itc_allowance": _flt(kw["itc"]),
		"ict_allowance": _flt(kw["ict"]),
		"gross_salary": _flt(kw["gross"]),
		"gross_bonus": _flt(kw["gross_bonus"]),
		"paye": _flt(kw["paye"]),
		"pension_employee": _flt(kw["pension"]),
		"pension_employer": _flt(kw["pension"]),
		"oh_employer": _flt(kw["oh"]),
		"maternity_employee": _flt(kw["maternity"]),
		"maternity_employer": _flt(kw["maternity"]),
		"net_before_cbhi": _flt(kw["net_before_cbhi"]),
		"cbhi": _flt(kw["cbhi"]),
		"net_salary": _flt(kw["net_salary"]),
		"muganga_sacco_social_fund": _flt(kw["sacco"]),
		"rpf": _flt(kw["rpf"]),
		"brd_loan": _flt(kw["brd"]),
		"sport_subscription": _flt(kw["sport"]),
		"insurance_sanlam": _flt(kw["sanlam"]),
		"insurance_prime": _flt(kw["prime"]),
		"other_deductions": _flt(kw["other"]),
		"total_deductions": _flt(kw["total_deductions"]),
		"net_paid": _flt(kw["net_paid"]),
		"compulsory_saving": _flt(kw["compulsory"]),
		"take_home": _flt(kw["take_home"]),
	}
