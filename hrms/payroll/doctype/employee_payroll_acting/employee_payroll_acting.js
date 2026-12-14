// Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
// License: GNU General Public License v3. See license.txt

frappe.ui.form.on("Employee Payroll Acting", {
	position(frm, cdt, cdn) {
		fill_acting_row(frm, cdt, cdn);
	},
});

function fill_acting_basics(frm) {
	(frm.doc.payroll_acting || []).forEach((row) => {
		fill_acting_row(frm, row.doctype, row.name);
	});
}

function fill_acting_row(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	if (!row || !row.position) {
		return;
	}
	frappe.call({
		method: "hrms.payroll.payroll_import.muganga_payroll_generate.acting_position_basic",
		args: {
			designation: row.position,
			employee: frm.doc.name,
		},
		callback(r) {
			const basic = r.message || 0;
			if (flt(row.basic_salary) !== flt(basic)) {
				frappe.model.set_value(cdt, cdn, "basic_salary", basic);
			}
			if (!basic) {
				frappe.show_alert({
					message: __("No employee in {0} has a Basic salary.", [row.position]),
					indicator: "orange",
				});
			}
		},
	});
}
