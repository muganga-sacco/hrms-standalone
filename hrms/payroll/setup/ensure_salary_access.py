# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""Salary access password is stored encrypted, not as a User field value."""

from __future__ import annotations


def ensure_salary_access():
	"""Kept for migrate. The password itself is stored with the site encryption key."""
	return
