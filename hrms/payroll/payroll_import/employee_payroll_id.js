// Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
// License: GNU General Public License v3. See license.txt

frappe.ui.form.on("Employee", {
	refresh(frm) {
		const field = frm.get_field("employee_number");
		if (field) {
			field.df.hidden = 0;
			field.df.read_only = 0;
			frm.set_df_property("employee_number", "hidden", 0);
			frm.set_df_property("employee_number", "read_only", 0);
			field.set_label(__("Employee Number"));
			field.set_description("");
			frm.refresh_field("employee_number");
		}
		if (!frm.is_new() && can_generate_payroll()) {
			frm.add_custom_button(__("Generate payroll"), () => prompt_generate_payroll(frm), __("Actions"));
		}
		if (typeof fill_acting_basics === "function") {
			fill_acting_basics(frm);
		}
	},
	generate_employee_payroll(frm) {
		prompt_generate_payroll(frm);
	},
});

function payroll_month_has_started(year, month_name) {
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
	const month_index = months.indexOf(month_name);
	const now = frappe.datetime.str_to_obj(frappe.datetime.nowdate());
	const payroll_year = parseInt(year, 10);
	if (!payroll_year || month_index < 0) {
		return false;
	}
	return (
		payroll_year < now.getFullYear() ||
		(payroll_year === now.getFullYear() && month_index <= now.getMonth())
	);
}

function can_generate_payroll() {
	if (frappe.session.user === "Administrator") {
		return true;
	}
	return (
		frappe.user.has_role("System Manager") ||
		frappe.user.has_role("HR Manager") ||
		frappe.user.has_role("HR User") ||
		frappe.user.has_role("HR")
	);
}

function prompt_generate_payroll(frm) {
	if (frm.is_new()) {
		frappe.msgprint(__("Save this Employee first."));
		return;
	}
	if (!can_generate_payroll()) {
		frappe.msgprint(__("Only HR can generate payroll from the Employee package."));
		return;
	}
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
	const run = (values) => {
		if (!payroll_month_has_started(values.payroll_year, values.payroll_month_name)) {
			frappe.msgprint(
				__("Payroll for {0} {1} cannot be generated yet. Generate it when that month starts.", [
					values.payroll_month_name,
					values.payroll_year,
				])
			);
			return;
		}
		frappe.call({
			method:
				"hrms.payroll.doctype.payroll_excel_upload.payroll_excel_upload.generate_payroll_from_employee",
			args: {
				employee: frm.doc.name,
				payroll_year: values.payroll_year,
				payroll_month_name: values.payroll_month_name,
				scope: values.scope,
			},
			freeze: true,
			freeze_message: __("Generating payroll from this Employee..."),
			callback(r) {
				if (r.exc) {
					return;
				}
				const created = (r.message && r.message.created) || [];
				const notes = (r.message && r.message.notes) || [];
				frappe.msgprint({
					title: __("Payroll generated"),
					message:
						created.map((row) => `${row.payroll_sheet_type}: ${row.imported} row(s)`).join("<br>") +
						(notes.length ? "<br><br>" + notes.join("<br>") : "") +
						"<br><br>" +
						__(
							"On Staff Payroll Dashboard, send this generated payroll for approval. Payslips open only after DAF and MD approve it."
						),
					indicator: "green",
				});
			},
		});
	};
	frappe.prompt(
		[
			{
				fieldname: "payroll_year",
				fieldtype: "Data",
				label: __("Year"),
				reqd: 1,
				default: String(now.getFullYear()),
			},
			{
				fieldname: "payroll_month_name",
				fieldtype: "Select",
				label: __("Month"),
				options: months.join("\n"),
				reqd: 1,
				default: months[now.getMonth()],
			},
			{
				fieldname: "scope",
				fieldtype: "Select",
				label: __("Who"),
				options: "This Employee\nAll Employees",
				reqd: 1,
				default: "This Employee",
			},
		],
		(values) => {
			if (frm.is_dirty()) {
				frm.save().then(() => run(values));
			} else {
				run(values);
			}
		},
		__("Generate payroll from Employee package")
	);
}
