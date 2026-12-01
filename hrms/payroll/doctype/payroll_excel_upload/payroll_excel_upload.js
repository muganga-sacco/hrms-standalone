// Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
// License: GNU General Public License v3. See license.txt

function upload_payroll_file_via_api(frm) {
	const pick_and_upload = () => {
		const input = document.createElement("input");
		input.type = "file";
		input.accept =
			".xlsx,.xls,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel";
		input.onchange = async () => {
			const file = input.files && input.files[0];
			if (!file) {
				return;
			}
			frappe.dom.freeze(__("Uploading {0}...", [file.name]));
			try {
				const form = new FormData();
				form.append("file", file, file.name);
				form.append("is_private", "1");
				form.append("folder", "Home");
				form.append("doctype", frm.doctype);
				form.append("docname", frm.docname);
				form.append("fieldname", "payroll_file");

				const response = await fetch("/api/method/upload_file", {
					method: "POST",
					headers: {
						"X-Frappe-CSRF-Token": frappe.csrf_token,
						Accept: "application/json",
					},
					body: form,
				});
				const data = await response.json();
				if (!response.ok || data.exc) {
					frappe.msgprint({
						title: __("Upload failed"),
						message: data.exc || data._server_messages || __("Could not upload file"),
						indicator: "red",
					});
					return;
				}
				const file_doc = data.message;
				const attach = frm.fields_dict.payroll_file;
				if (attach) {
					await attach.parse_validate_and_set_in_model(file_doc.file_url);
					attach.set_value(file_doc.file_url);
					attach.refresh();
				} else {
					await frm.set_value("payroll_file", file_doc.file_url);
				}
				if (frm.attachments) {
					frm.attachments.update_attachment(file_doc);
				}
				frm.refresh_field("payroll_file");
				frappe.show_alert({ message: __("File uploaded — you can save now"), indicator: "green" });
			} finally {
				frappe.dom.unfreeze();
			}
		};
		input.click();
	};

	// Do not save before upload on new docs: payroll_file is mandatory and save would fail first.
	if (!frm.is_new() && frm.is_dirty()) {
		frm.save().then(pick_and_upload);
	} else {
		pick_and_upload();
	}
}

function patch_payroll_file_attach_button(frm) {
	const attach = frm.fields_dict.payroll_file;
	if (!attach || attach._payroll_api_upload_patched) {
		return;
	}
	attach._payroll_api_upload_patched = true;
	attach.on_attach_click = () => upload_payroll_file_via_api(frm);
}

const PAYROLL_MONTHS = [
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

function selected_payroll_period(frm) {
	const raw = frm.doc.payroll_month;
	if (raw) {
		const parts = String(raw).split("-");
		const year = parts[0];
		const month_index = parseInt(parts[1] || "1", 10) - 1;
		if (year && month_index >= 0 && month_index <= 11) {
			return { year, month_index };
		}
	}
	const now = frappe.datetime.str_to_obj(frappe.datetime.nowdate());
	return { year: String(now.getFullYear()), month_index: now.getMonth() };
}

function write_payroll_month(frm) {
	const year = frm.doc.payroll_year;
	const month_index = PAYROLL_MONTHS.indexOf(frm.doc.payroll_month_name);
	if (!year || month_index < 0) {
		return;
	}
	const value = `${year}-${String(month_index + 1).padStart(2, "0")}-01`;
	if (frm.doc.payroll_month !== value) {
		frm.set_value("payroll_month", value);
	}
}

function apply_company(frm, company) {
	if (!company) {
		return;
	}
	const field = frm.fields_dict.company;
	if (field) {
		field.value = company;
		if (field.set_disp_area) {
			field.set_disp_area(company);
		}
	}
	if (frm.doc.company === company) {
		field && field.refresh();
		return;
	}
	frm.doc.company = company;
	return frm.set_value("company", company);
}

function fill_company(frm) {
	const preferred =
		frappe.defaults.get_user_default("Company") || frappe.defaults.get_default("company");
	if (frm.doc.company) {
		return Promise.resolve(apply_company(frm, frm.doc.company));
	}
	if (!frm._company_lookup) {
		frm._company_lookup = frappe.db
			.get_list("Company", { fields: ["name"], order_by: "name asc", limit: 20 })
			.then((rows) => {
				const names = (rows || []).map((row) => row.name).filter(Boolean);
				return names.includes(preferred) ? preferred : names[0] || preferred || "";
			})
			.catch(() => preferred || "");
	}
	return frm._company_lookup.then((company) => apply_company(frm, company));
}

function fill_period(frm) {
	if (frm._period_initialized || !frm.fields_dict.payroll_year) {
		return;
	}
	frm._period_initialized = true;
	const period = frm.is_new() ? selected_payroll_period({ doc: {} }) : selected_payroll_period(frm);
	const year = String(period.year);
	const month_name = PAYROLL_MONTHS[period.month_index];
	if (frm.doc.payroll_year !== year) {
		frm.set_value("payroll_year", year);
	}
	if (frm.doc.payroll_month_name !== month_name) {
		frm.set_value("payroll_month_name", month_name);
	}
	write_payroll_month(frm);
}

frappe.ui.form.on("Payroll Excel Upload", {
	setup(frm) {
		const now = frappe.datetime.str_to_obj(frappe.datetime.nowdate());
		const year_df = frappe.meta.get_docfield(frm.doctype, "payroll_year");
		const month_df = frappe.meta.get_docfield(frm.doctype, "payroll_month_name");
		if (year_df) {
			year_df.default = String(now.getFullYear());
		}
		if (month_df) {
			month_df.default = PAYROLL_MONTHS[now.getMonth()];
		}
	},
	onload(frm) {
		patch_payroll_file_attach_button(frm);
		if (!frm.doc.payroll_sheet_type || frm.doc.payroll_sheet_type === "Auto Detect") {
			frm.set_value("payroll_sheet_type", "Staff Payroll");
		}
		fill_company(frm);
		fill_period(frm);
	},
	validate(frm) {
		return fill_company(frm);
	},
	payroll_year(frm) {
		write_payroll_month(frm);
	},
	payroll_month_name(frm) {
		write_payroll_month(frm);
	},
	refresh(frm) {
		patch_payroll_file_attach_button(frm);
		fill_company(frm);
		fill_period(frm);
		frm.clear_custom_buttons();
		payroll_excel_set_indicator(frm);

		if (frm.doc.docstatus !== 0 && !frm.is_new()) {
			return;
		}

		const acting = frappe.boot.hrms_acting || {};
		const is_hr =
			frappe.session.user === "Administrator" ||
			frappe.user.has_role("HR Manager") ||
			frappe.user.has_role("HR User") ||
			acting.hr;
		const is_daf =
			frappe.session.user === "Administrator" ||
			frappe.user.has_role("DAF") ||
			acting.daf;
		const is_md =
			frappe.session.user === "Administrator" ||
			frappe.user.has_role("MD") ||
			acting.md;
		const can_edit_file = ["Draft", "Imported", "Failed", "Rejected"].includes(frm.doc.status || "Draft");
		const upload_action = () => upload_payroll_file_via_api(frm);

		if (is_hr && frm.is_new()) {
			frm.add_custom_button(__("Upload Excel File"), upload_action);
			return;
		}

		if (is_hr && can_edit_file) {
			frm.add_custom_button(__("Generate from Employee data"), () => {
				const run = () => {
					frappe.call({
						method:
							"hrms.payroll.doctype.payroll_excel_upload.payroll_excel_upload.generate_payroll_from_hr",
						args: { docname: frm.doc.name },
						freeze: true,
						freeze_message: __("Generating payroll..."),
						callback(r) {
							if (!r.exc) {
								frappe.show_alert({
									message: __("Generated {0} record(s)", [r.message.imported]),
									indicator: "green",
								});
								frm.reload_doc();
							}
						},
					});
				};
				if (frm.is_dirty()) {
					frm.save().then(run);
				} else {
					run();
				}
			}).addClass("btn-primary");
			frm.add_custom_button(__("Upload Excel File"), upload_action);
		}

		if (is_hr && can_edit_file && frm.doc.payroll_file) {
			frm.add_custom_button(__("Replace Excel File"), upload_action);
			frm.add_custom_button(__("Refresh Logo & Signatures"), () => {
				frappe.call({
					method:
						"hrms.payroll.doctype.payroll_excel_upload.payroll_excel_upload.refresh_sheet_layout_from_excel",
					args: { docname: frm.doc.name },
					freeze: true,
					callback(r) {
						if (!r.exc) {
							frappe.show_alert({ message: __("Sheet layout updated from Excel"), indicator: "green" });
							frm.reload_doc();
						}
					},
				});
			});
			frm.add_custom_button(__("Import from Excel"), () => {
				const run_import = () => {
					frappe.call({
						method: "hrms.payroll.doctype.payroll_excel_upload.payroll_excel_upload.import_payroll_excel",
						args: { docname: frm.doc.name },
						freeze: true,
						freeze_message: __("Importing payroll..."),
						callback(r) {
							if (!r.exc) {
								frappe.show_alert({
									message: __("Imported {0} record(s)", [r.message.imported]),
									indicator: "green",
								});
								frm.reload_doc();
							}
						},
					});
				};
				if (frm.is_dirty()) {
					frm.save().then(run_import);
				} else {
					run_import();
				}
			});
		}

		if (frm.doc.imported_records && frm.doc.payroll_month && (is_hr || is_daf || is_md)) {
			frm.add_custom_button(__("Export Excel"), () => {
				const params = new URLSearchParams({ payroll_month: frm.doc.payroll_month });
				if (frm.doc.company) {
					params.set("company", frm.doc.company);
				}
				params.set("payroll_sheet_type", frm.doc.payroll_sheet_type || "Staff Payroll");
				window.open(
					`/api/method/hrms.payroll.doctype.imported_payroll_record.imported_payroll_record.download_payroll_month_excel?${params}`,
					"_blank"
				);
			});
		}

		if (is_hr && frm.doc.status === "Imported") {
			frm.add_custom_button(__("Send for Approval"), () => {
				const run = () => {
					frappe.call({
						method:
							"hrms.payroll.doctype.payroll_excel_upload.payroll_excel_upload.submit_payroll_excel_for_approval",
						args: { docname: frm.doc.name },
						freeze: true,
						callback(r) {
							if (!r.exc) {
								frappe.show_alert({
									message: __("Sent to DAF. Confirm the figures match the signed payroll."),
									indicator: "blue",
								});
								frm.reload_doc();
							}
						},
					});
				};
				if (frm.is_dirty()) {
					frm.save().then(run);
				} else {
					run();
				}
			}).addClass("btn-primary");
		}

		payroll_excel_render_form_preview(frm);

		if (is_daf && frm.doc.status === "Pending DAF") {
			frm.add_custom_button(__("Approve"), () => {
				payroll_excel_open_preview(frm, () => {
					frappe.call({
						method:
							"hrms.payroll.doctype.payroll_excel_upload.payroll_excel_upload.daf_approve_payroll_excel",
						args: { docname: frm.doc.name },
						freeze: true,
						callback() {
							frm.reload_doc();
						},
					});
				});
			}).addClass("btn-primary");
		}

		if (is_md && frm.doc.status === "Pending MD") {
			frm.add_custom_button(__("Approve"), () => {
				payroll_excel_open_preview(frm, () => {
					frappe.call({
						method:
							"hrms.payroll.doctype.payroll_excel_upload.payroll_excel_upload.md_approve_payroll_excel",
						args: { docname: frm.doc.name },
						freeze: true,
						callback() {
							frm.reload_doc();
						},
					});
				});
			}).addClass("btn-primary");
		}

		if (
			((is_daf && frm.doc.status === "Pending DAF") || (is_md && frm.doc.status === "Pending MD"))
		) {
			frm.add_custom_button(__("Reject"), () => {
				frappe.prompt(
					[
						{
							fieldname: "rejection_reason",
							fieldtype: "Small Text",
							label: __("Reason"),
							reqd: 1,
						},
					],
					(values) => {
						frappe.call({
							method: "hrms.payroll.doctype.payroll_excel_upload.payroll_excel_upload.reject_payroll_excel",
							args: {
								docname: frm.doc.name,
								rejection_reason: values.rejection_reason,
							},
							freeze: true,
							callback() {
								frm.reload_doc();
							},
						});
					},
					__("Reject Payroll Excel")
				);
			});
		}
	},
});

function payroll_excel_ensure_dashboard(done) {
	frappe.provide("hrms");
	const css = "/assets/hrms/css/staff_payroll_dashboard.css?v=20261110p";
	if (!$("#staff-payroll-dashboard-css").length) {
		$(`<link id="staff-payroll-dashboard-css" rel="stylesheet" href="${css}">`).appendTo("head");
	}
	if (!$("#payroll-excel-form-preview-css").length) {
		$(`<style id="payroll-excel-form-preview-css">
			[data-fieldname="payroll_preview"] .staff-payroll-dashboard .sheet-wrap {
				max-height: 70vh;
			}
		</style>`).appendTo("head");
	}
	if (hrms.StaffPayrollDashboard) {
		done();
		return;
	}
	frappe.require(
		"/assets/hrms/payroll/page/staff_payroll_dashboard/staff_payroll_dashboard.js",
		() => done()
	);
}

function payroll_excel_render_form_preview(frm) {
	if (frm.is_new() || !frm.doc.payroll_month) {
		return;
	}
	if (!["Imported", "Pending DAF", "Pending MD", "Approved"].includes(frm.doc.status || "")) {
		return;
	}
	payroll_excel_ensure_dashboard(() => {
		const field = frm.get_field("payroll_preview");
		if (!field || !field.$wrapper) {
			return;
		}
		const wrap = field.$wrapper;
		wrap.addClass("staff-payroll-dashboard");
		wrap.html('<div class="sheet-host"></div>');
		const dash = Object.create(hrms.StaffPayrollDashboard.prototype);
		dash.wrapper = wrap;
		dash.sheet_host = wrap.find(".sheet-host");
		dash.company = frm.doc.company;
		dash.payroll_month = frm.doc.payroll_month;
		dash.get_filters = () => ({
			company: frm.doc.company || null,
			payroll_month: frm.doc.payroll_month,
			payroll_sheet_type: frm.doc.payroll_sheet_type || "Staff Payroll",
			payroll_excel_upload: frm.doc.name,
		});
		dash.load_data({ silent: true });
	});
}

function payroll_excel_open_preview(frm, on_approve) {
	payroll_excel_ensure_dashboard(() => {
		const d = new frappe.ui.Dialog({
			title: __("{0} — {1}", [frm.doc.payroll_sheet_type || __("Payroll"), frm.doc.payroll_period_label || frm.doc.name]),
			size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "preview" }],
			primary_action_label: on_approve ? __("Approve") : __("Close"),
			primary_action() {
				d.hide();
				if (on_approve) {
					on_approve();
				}
			},
		});
		d.$wrapper.addClass("payroll-excel-preview-dialog");
		if (!$("#payroll-excel-preview-dialog-css").length) {
			$(`<style id="payroll-excel-preview-dialog-css">
				.payroll-excel-preview-dialog .modal-dialog { width: 96vw; max-width: 96vw; }
				.payroll-excel-preview-dialog .modal-body { max-height: 78vh; overflow: hidden; }
				.payroll-excel-preview-dialog .staff-payroll-dashboard .sheet-wrap { max-height: 70vh; }
			</style>`).appendTo("head");
		}
		d.show();
		const wrap = d.fields_dict.preview.$wrapper;
		wrap.addClass("staff-payroll-dashboard");
		wrap.html('<div class="sheet-host"></div>');
		const dash = Object.create(hrms.StaffPayrollDashboard.prototype);
		dash.wrapper = wrap;
		dash.sheet_host = wrap.find(".sheet-host");
		dash.company = frm.doc.company;
		dash.payroll_month = frm.doc.payroll_month;
		dash.get_filters = () => ({
			company: frm.doc.company || null,
			payroll_month: frm.doc.payroll_month,
			payroll_sheet_type: frm.doc.payroll_sheet_type || "Staff Payroll",
			payroll_excel_upload: frm.doc.name,
		});
		dash.load_data();
	});
}

function payroll_excel_set_indicator(frm) {
	const colors = {
		Draft: "gray",
		Imported: "orange",
		"Pending DAF": "blue",
		"Pending MD": "purple",
		Approved: "green",
		Rejected: "red",
		Failed: "red",
	};
	if (frm.doc.status) {
		frm.page.set_indicator(__(frm.doc.status), colors[frm.doc.status] || "gray");
	}
}
