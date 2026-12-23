frappe.provide("hrms.salary_access");

hrms.salary_access.prompt_set_password = function (done) {
	frappe.call({
		method: "hrms.payroll.payroll_import.salary_access.salary_access_status",
		callback(r) {
			const status = r.message || {};
			if (!status.applies) {
				done && done(true);
				return;
			}
			const fields = [];
			if (status.password_set) {
				fields.push({
					fieldname: "current_password",
					fieldtype: "Password",
					label: __("Current salary password"),
					reqd: 1,
				});
			}
			fields.push(
				{
					fieldname: "new_password",
					fieldtype: "Password",
					label: __("New salary password"),
					reqd: 1,
				},
				{
					fieldname: "confirm_password",
					fieldtype: "Password",
					label: __("Confirm salary password"),
					reqd: 1,
				}
			);
			frappe.prompt(
				fields,
				(values) => {
					if (values.new_password !== values.confirm_password) {
						frappe.msgprint(__("The two new passwords do not match."));
						return;
					}
					frappe.call({
						method: "hrms.payroll.payroll_import.salary_access.set_salary_access_password",
						args: {
							new_password: values.new_password,
							current_password: values.current_password,
						},
						callback() {
							frappe.show_alert({
								message: __("Salary password saved."),
								indicator: "green",
							});
							done && done(true);
						},
					});
				},
				__("Set salary password"),
				__("Save")
			);
		},
	});
};

hrms.salary_access.prompt_unlock = function (done) {
	frappe.call({
		method: "hrms.payroll.payroll_import.salary_access.salary_access_status",
		callback(r) {
			const status = r.message || {};
			if (!status.applies || status.unlocked) {
				done && done(true);
				return;
			}
			if (!status.password_set) {
				hrms.salary_access.prompt_set_password(done);
				return;
			}
			frappe.prompt(
				[
					{
						fieldname: "password",
						fieldtype: "Password",
						label: __("Salary access password"),
						reqd: 1,
					},
				],
				(values) => {
					frappe.call({
						method: "hrms.payroll.payroll_import.salary_access.unlock_salary_access",
						args: { password: values.password },
						callback() {
							done && done(true);
						},
					});
				},
				__("Salary access"),
				__("Open")
			);
		},
	});
};

hrms.salary_access.show_settings_control = function (frm) {
	if (!frm || frm.doctype !== "Payroll Settings") {
		return;
	}
	frm.add_custom_button(__("Set salary password"), () => {
		hrms.salary_access.prompt_set_password();
	});
	const $host = frm.$wrapper.find(".form-layout").first();
	if (!$host.length || $host.find(".salary-password-box").length) {
		return;
	}
	const $box = $(`
		<div class="salary-password-box" style="margin: 0 0 16px; padding: 12px 14px; border: 1px solid var(--border-color); border-radius: 8px;">
			<div style="font-weight: 600; margin-bottom: 4px;">${__("Salary access password")}</div>
			<div class="text-muted" style="margin-bottom: 8px;">${__("This password is for your own login. Set it before opening salary data.")}</div>
			<button class="btn btn-primary btn-sm btn-set-salary-password">${__("Set salary password")}</button>
		</div>
	`);
	$box.find(".btn-set-salary-password").on("click", () => {
		hrms.salary_access.prompt_set_password();
	});
	$host.prepend($box);
};

frappe.ui.form.on("Payroll Settings", {
	refresh(frm) {
		hrms.salary_access.show_settings_control(frm);
	},
});

frappe.ui.form.on("User", {
	refresh(frm) {
		if (
			frm.doc.name !== frappe.session.user &&
			(frappe.session.user === "Administrator" || frappe.user.has_role("System Manager"))
		) {
			frm.add_custom_button(__("Clear salary password"), () => {
				frappe.confirm(__("Clear this user's salary password? They will set a new one."), () => {
					frappe.call({
						method: "hrms.payroll.payroll_import.salary_access.clear_salary_access_password",
						args: { user: frm.doc.name },
						callback() {
							frappe.show_alert({
								message: __("Salary password cleared."),
								indicator: "green",
							});
						},
					});
				});
			});
		}
	},
});

frappe.ui.form.on("Employee", {
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}
		hrms.salary_access.prompt_unlock((ok) => {
			if (ok && frm.doc.__onload && frm.doc.__onload.salary_access_locked) {
				frm.reload_doc();
			}
		});
	},
});
