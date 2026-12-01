// Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
// License: GNU General Public License v3. See license.txt

frappe.ui.form.on("Payroll Award", {
	setup(frm) {
		frm.set_query("award_title", () => ({
			filters: {
				award_type: frm.doc.award_type || "Fidelity Bonus",
			},
		}));
	},
	award_type(frm) {
		if (frm.doc.award_title) {
			frm.set_value("award_title", "");
		}
	},
	onload(frm) {
		if (frm.is_new()) {
			const now = frappe.datetime.str_to_obj(frappe.datetime.nowdate());
			const months = [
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
			];
			if (!frm.doc.payroll_year) {
				frm.set_value("payroll_year", String(now.getFullYear()));
			}
			if (!frm.doc.payroll_month_name) {
				frm.set_value("payroll_month_name", months[now.getMonth()]);
			}
			if (!frm.doc.award_type) {
				frm.set_value("award_type", "Fidelity Bonus");
			}
		}
	},
});
