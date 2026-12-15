// Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
// License: GNU General Public License v3. See license.txt

(function () {
	const existing = frappe.listview_settings["Employee"] || {};
	const original_onload = existing.onload;

	existing.onload = function (listview) {
		if (original_onload) {
			original_onload(listview);
		}
		const can_generate =
			frappe.session.user === "Administrator" ||
			frappe.user.has_role("System Manager") ||
			frappe.user.has_role("HR Manager") ||
			frappe.user.has_role("HR User") ||
			frappe.user.has_role("HR");
		if (!can_generate) {
			return;
		}
		listview.page.add_inner_button(__("Generate payroll"), () => {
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
			frappe.prompt(
				[
					{
						fieldname: "company",
						fieldtype: "Link",
						options: "Company",
						label: __("Company"),
						reqd: 1,
						default: frappe.defaults.get_user_default("Company"),
					},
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
				],
				(values) => {
					const months_started = [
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
					const month_index = months_started.indexOf(values.payroll_month_name);
					const now = frappe.datetime.str_to_obj(frappe.datetime.nowdate());
					const payroll_year = parseInt(values.payroll_year, 10);
					const started =
						payroll_year < now.getFullYear() ||
						(payroll_year === now.getFullYear() && month_index <= now.getMonth());
					if (!started) {
						frappe.msgprint(
							__(
								"Payroll for {0} {1} cannot be generated yet. Generate it when that month starts.",
								[values.payroll_month_name, values.payroll_year]
							)
						);
						return;
					}
					frappe.call({
						method:
							"hrms.payroll.doctype.payroll_excel_upload.payroll_excel_upload.generate_payroll_from_employees",
						args: {
							employees: [],
							company: values.company,
							payroll_year: values.payroll_year,
							payroll_month_name: values.payroll_month_name,
						},
						freeze: true,
						freeze_message: __("Generating payroll..."),
						callback(r) {
							if (r.exc) {
								return;
							}
							const created = (r.message && r.message.created) || [];
							const notes = (r.message && r.message.notes) || [];
							frappe.msgprint({
								title: __("Payroll generated"),
								message:
									created
										.map((row) => `${row.payroll_sheet_type}: ${row.imported} row(s)`)
										.join("<br>") +
									(notes.length ? "<br><br>" + notes.join("<br>") : "") +
									"<br><br>" +
									__(
										"On Staff Payroll Dashboard, send this generated payroll for approval. Payslips open only after DAF and MD approve it."
									),
								indicator: "green",
							});
							listview.refresh();
						},
					});
				},
				__("Generate payroll")
			);
		});
	};

	frappe.listview_settings["Employee"] = existing;
})();
