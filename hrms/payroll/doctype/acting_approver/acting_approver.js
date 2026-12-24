// Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
// License: GNU General Public License v3. See license.txt

frappe.ui.form.on("Acting Approver", {
	refresh(frm) {
		if (frm.is_new() || !frm.doc.enabled) {
			return;
		}
		frm.add_custom_button(__("Disable acting"), () => {
			frappe.confirm(__("Disable this acting? The main person can approve again."), () => {
				frm.set_value("enabled", 0);
				frm.save();
			});
		});
	},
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
