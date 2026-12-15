# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""Employee Bank Name is a Bank record, so HR can add and remove banks."""

from __future__ import annotations

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter


def ensure_bank_link() -> None:
	if not frappe.db.exists("DocType", "Bank"):
		return
	if not frappe.db.exists("DocType", "Employee"):
		return
	_seed_banks_from_employees()
	make_property_setter(
		"Employee",
		"bank_name",
		"fieldtype",
		"Link",
		"Select",
		validate_fields_for_doctype=False,
	)
	make_property_setter(
		"Employee",
		"bank_name",
		"options",
		"Bank",
		"Text",
		validate_fields_for_doctype=False,
	)
	frappe.clear_cache(doctype="Employee")


def _seed_banks_from_employees() -> None:
	rows = frappe.db.sql(
		"""
		select distinct bank_name
		from `tabEmployee`
		where ifnull(bank_name, '') != ''
		"""
	)
	for (name,) in rows:
		bank = (name or "").strip()
		if bank and not frappe.db.exists("Bank", bank):
			frappe.get_doc({"doctype": "Bank", "bank_name": bank}).insert(ignore_permissions=True)
