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
			const set_dialog = frappe.prompt(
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
			hrms.salary_access.hide_password_strength(set_dialog, "current_password");
		},
	});
};

hrms.salary_access.hide_password_strength = function (dialog, fieldname) {
	const field = dialog && dialog.fields_dict && dialog.fields_dict[fieldname];
	if (!field) {
		return;
	}
	if (field.disable_password_checks) {
		field.disable_password_checks();
	}
	if (field.indicator) {
		field.indicator.addClass("hidden");
	}
	if (field.message) {
		field.message.addClass("hidden");
	}
};

hrms.salary_access.prompt_unlock = function (done) {
	const ready = hrms.salary_access.lock_pending || Promise.resolve();
	ready.then(() => {
	frappe.call({
		method: "hrms.payroll.payroll_import.salary_access.salary_access_status",
		callback(r) {
			const status = r.message || {};
			if (!status.applies || status.unlocked) {
				done && done(true);
				return;
			}
			if (!status.password_set) {
				if (status.required) {
					hrms.salary_access.prompt_set_password(done);
					return;
				}
				done && done(true);
				return;
			}
			const unlock_dialog = frappe.prompt(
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
			hrms.salary_access.hide_password_strength(unlock_dialog, "password");
		},
	});
	});
};

hrms.salary_access.add_optional_set_button = function ($parent) {
	if (!$parent || !$parent.length || $parent.find(".btn-salary-password").length) {
		return;
	}
	frappe.call({
		method: "hrms.payroll.payroll_import.salary_access.salary_access_status",
		callback(r) {
			const status = r.message || {};
			if (!status.applies || status.required) {
				return;
			}
			const $btn = $(
				`<button class="btn btn-default btn-sm btn-salary-password">${__("Set salary password")}</button>`
			);
			$btn.on("click", () => hrms.salary_access.prompt_set_password());
			$parent.prepend($btn);
		},
	});
};

hrms.salary_access.show_settings_control = function (frm) {
	if (!frm || frm.doctype !== "Payroll Settings") {
		return;
	}
	frappe.call({
		method: "hrms.payroll.payroll_import.salary_access.salary_access_status",
		callback(r) {
			const status = r.message || {};
			if (!status.applies) {
				return;
			}
			frm.add_custom_button(__("Set salary password"), () => {
				hrms.salary_access.prompt_set_password();
			});
			const $host = frm.$wrapper.find(".form-layout").first();
			if (!$host.length || $host.find(".salary-password-box").length) {
				return;
			}
			const note = status.required
				? __("HR must set this password and enter it again after leaving salary data.")
				: __("Optional for DAF and MD. If you do not set it, salary data stays open. If you set it, salary data asks for it again after you leave the page.");
			const $box = $(`
				<div class="salary-password-box" style="margin: 0 0 16px; padding: 12px 14px; border: 1px solid var(--border-color); border-radius: 8px;">
					<div style="font-weight: 600; margin-bottom: 4px;">${__("Salary access password")}</div>
					<div class="text-muted" style="margin-bottom: 8px;">${note}</div>
					<button class="btn btn-primary btn-sm btn-set-salary-password">${__("Set salary password")}</button>
				</div>
			`);
			$box.find(".btn-set-salary-password").on("click", () => {
				hrms.salary_access.prompt_set_password();
			});
			$host.prepend($box);
		},
	});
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

hrms.salary_access.lock_pending = Promise.resolve();
hrms.salary_access.lock = function () {
	hrms.salary_access.lock_pending = new Promise((resolve) => {
		frappe.call({
			method: "hrms.payroll.payroll_import.salary_access.lock_salary_access",
			callback() {
				resolve();
			},
			error() {
				resolve();
			},
		});
	});
	return hrms.salary_access.lock_pending;
};

(function () {
	const is_salary_route = (route) => {
		if (!route || !route.length) {
			return false;
		}
		if (route[0] === "staff-payroll-dashboard" || route[0] === "variable-dashboard") {
			return true;
		}
		if (route[0] === "Form" && (route[1] === "Employee" || route[1] === "Payslip Request")) {
			return true;
		}
		return route[0] === "List" && route[1] === "Payslip Request";
	};
	let last_route = "";
	const sync_lock = () => {
		const route = frappe.get_route ? frappe.get_route() : [];
		const current = (route || []).join("/");
		const previous = last_route.split("/");
		if (last_route && last_route !== current && is_salary_route(previous)) {
			hrms.salary_access.lock();
		}
		last_route = current;
	};
	if (frappe.router && frappe.router.on) {
		frappe.router.on("change", sync_lock);
	}
})();

hrms.salary_access.employee_salary_fields = [
	"bank_ac_no",
	"payroll_basic_salary",
	"payroll_transport_allowance",
	"payroll_itc_allowance",
	"payroll_ict_allowance",
	"payroll_sport_subscription",
	"payroll_insurance_sanlam",
	"payroll_insurance_prime",
	"payroll_rpf",
	"payroll_has_brd_loan",
	"payroll_compulsory_saving",
	"payroll_compulsory_saving_account",
	"receives_lumpsum",
	"payroll_lumpsum_amount",
	"payroll_performance_score",
];

hrms.salary_access.salary_tab_active = function (frm) {
	const tab = frm.get_active_tab && frm.get_active_tab();
	if (tab && tab.df) {
		return tab.df.fieldname === "salary_information";
	}
	return frm.$wrapper.find(".nav-link.active").attr("data-fieldname") === "salary_information";
};

hrms.salary_access.blank_employee_salary = function (frm) {
	hrms.salary_access.employee_salary_fields.forEach((fieldname) => {
		if (frm.fields_dict[fieldname]) {
			frm.doc[fieldname] = null;
			frm.refresh_field(fieldname);
		}
	});
	(frm.doc.payroll_acting || []).forEach((row) => {
		row.basic_salary = null;
	});
	if (frm.fields_dict.payroll_acting) {
		frm.refresh_field("payroll_acting");
	}
};

hrms.salary_access.ask_employee_salary = function (frm) {
	hrms.salary_access.prompt_unlock((ok) => {
		if (ok) {
			frm.reload_doc();
		} else {
			hrms.salary_access.blank_employee_salary(frm);
		}
	});
};

frappe.ui.form.on("Employee", {
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}
		if (!frm.$wrapper.data("salary-tab-bound")) {
			frm.$wrapper.data("salary-tab-bound", 1);
			frm.$wrapper.on("shown.bs.tab", ".nav-link", function () {
				const fieldname = $(this).attr("data-fieldname");
				if (fieldname === "salary_information") {
					if (frm._salary_tab_open) {
						return;
					}
					frm._salary_tab_open = true;
					hrms.salary_access.lock();
					hrms.salary_access.blank_employee_salary(frm);
					hrms.salary_access.ask_employee_salary(frm);
					return;
				}
				if (frm._salary_tab_open) {
					hrms.salary_access.lock();
					hrms.salary_access.blank_employee_salary(frm);
				}
				frm._salary_tab_open = false;
			});
		}
		if (hrms.salary_access.salary_tab_active(frm) && !frm._salary_tab_open) {
			frm._salary_tab_open = true;
			hrms.salary_access.prompt_unlock((ok) => {
				if (ok && frm.doc.__onload && frm.doc.__onload.salary_access_locked) {
					frm.reload_doc();
				}
				if (!ok) {
					hrms.salary_access.blank_employee_salary(frm);
				}
			});
		}
	},
});
