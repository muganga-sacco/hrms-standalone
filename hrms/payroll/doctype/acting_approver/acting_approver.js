// Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
// License: GNU General Public License v3. See license.txt

frappe.ui.form.on("Acting Approver", {
	principal_employee(frm) {
		if (frm.doc.principal_employee === frm.doc.acting_employee) {
			frm.set_value("acting_employee", "");
		}
	},
	acting_employee(frm) {
		if (frm.doc.principal_employee === frm.doc.acting_employee) {
			frappe.msgprint(__("Acting person cannot be the person who is away."));
			frm.set_value("acting_employee", "");
		}
	},
});
