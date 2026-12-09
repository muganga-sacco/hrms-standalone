# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""Statutory figures matching Muganga Staff / Lumpsum / Variable Excel files."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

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


def calculate_variable(amount) -> dict:
	"""Variable Excel: bonus as gross, 30% PAYE, full RSSB (pension, OH, maternity, CBHI)."""
	rates = _rates()
	gross = _d(amount)
	paye = gross * rates["flat_paye_rate"]
	pension = gross * rates["pension_rate"]
	oh = gross * rates["oh_rate"]
	maternity = gross * rates["maternity_rate"]
	net_before_cbhi = gross - paye - pension - maternity
	cbhi = net_before_cbhi * rates["cbhi_rate"]
	net_salary = net_before_cbhi - cbhi
	total_deductions = paye + pension + maternity + cbhi
	return _result(
		basic=gross,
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
