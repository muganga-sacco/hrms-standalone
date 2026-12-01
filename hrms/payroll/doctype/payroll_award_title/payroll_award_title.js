// Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
// License: GNU General Public License v3. See license.txt

frappe.ui.form.on("Payroll Award Title", {
	title(frm) {
		if (frm.doc.title) {
			frm.set_value("title", frm.doc.title.trim().toUpperCase());
		}
	},
});
