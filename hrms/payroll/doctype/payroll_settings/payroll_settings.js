// Copyright (c) 2020, Frappe Technologies Pvt. Ltd. and contributors
// For license information, please see license.txt

frappe.ui.form.on('Payroll Settings', {
	refresh: function (frm) {
		frm.set_query("sender", () => {
			return {
				filters: {
					enable_outgoing: 1,
				},
			};
		});
		frm.set_query("payslip_email_account", () => {
			return {
				filters: {
					enable_outgoing: 1,
				},
			};
		});
		if (frappe.boot.hrms_can_add_cachet) {
			frm.add_custom_button(__("Add Cachet"), () => {
				hrms.payroll.add_cachet();
			});
		}
		frm.add_custom_button(__("Email Accounts"), () => {
			frappe.set_route("List", "Email Account");
		});
		if (hrms.salary_access && hrms.salary_access.show_settings_control) {
			hrms.salary_access.show_settings_control(frm);
		}
	},

	encrypt_salary_slips_in_emails: function(frm) {
		let encrypt_state = frm.doc.encrypt_salary_slips_in_emails;
		frm.set_df_property('password_policy', 'reqd', encrypt_state);
	},

	validate: function(frm) {
		let policy = frm.doc.password_policy;
		if (policy) {
			if (policy.includes(' ') || policy.includes('--')) {
				frappe.msgprint(__("Password policy cannot contain spaces or simultaneous hyphens. The format will be restructured automatically"));
			}
			frm.set_value('password_policy', policy.split(new RegExp(" |-", 'g')).filter((token) => token).join('-'));
		}
	},
});
