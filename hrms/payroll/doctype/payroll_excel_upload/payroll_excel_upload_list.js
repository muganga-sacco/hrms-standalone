// Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
// License: GNU General Public License v3. See license.txt

frappe.listview_settings["Payroll Excel Upload"] = {
	get_indicator(doc) {
		const colors = {
			Draft: "gray",
			Imported: "orange",
			"Pending DAF": "blue",
			"Pending MD": "purple",
			Approved: "green",
			Rejected: "red",
			Failed: "red",
		};
		return [__(doc.status), colors[doc.status] || "gray", `status,=,${doc.status}`];
	},

	onload(listview) {
		const acting = frappe.boot.hrms_acting || {};
		const is_daf =
			frappe.session.user === "Administrator" ||
			frappe.user.has_role("DAF") ||
			acting.daf;
		const is_md =
			frappe.session.user === "Administrator" ||
			frappe.user.has_role("MD") ||
			acting.md;
		const is_hr =
			frappe.session.user === "Administrator" ||
			frappe.user.has_role("HR Manager") ||
			frappe.user.has_role("HR User") ||
			acting.hr;
		if (is_hr) {
			listview.page.add_inner_button(__("Generate payroll for month"), () => {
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
						frappe.call({
							method:
								"hrms.payroll.doctype.payroll_excel_upload.payroll_excel_upload.run_month_payroll",
							args: values,
							freeze: true,
							freeze_message: __("Generating Staff, Lumpsum, and Variable..."),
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
					__("Generate payroll for month")
				);
			});
		}
		if (is_hr && !is_daf && !is_md) {
			return;
		}
		if (is_daf && !is_md) {
			listview.filter_area.add("Payroll Excel Upload", "status", "=", "Pending DAF");
		} else if (is_md && !is_daf) {
			listview.filter_area.add("Payroll Excel Upload", "status", "=", "Pending MD");
		} else if (is_daf || is_md) {
			listview.filter_area.add("Payroll Excel Upload", "status", "in", ["Pending DAF", "Pending MD"]);
		}
	},
};
