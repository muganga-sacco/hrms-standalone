// Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
// License: GNU General Public License v3. See license.txt

const MONTHS = [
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

function current_period() {
	const now = frappe.datetime.str_to_obj(frappe.datetime.nowdate());
	return {
		year: String(now.getFullYear()),
		month: MONTHS[now.getMonth()],
	};
}

function set_payroll_month(frm) {
	const index = MONTHS.indexOf(frm.doc.payroll_month_name);
	if (!frm.doc.payroll_year || index < 0) {
		return;
	}
	frm.doc.payroll_month = `${frm.doc.payroll_year}-${String(index + 1).padStart(2, "0")}-01`;
	frm.refresh_field("payroll_month");
}

function fill_period(frm) {
	if (!frm.is_new() || frm._period_filled) {
		return;
	}
	frm._period_filled = true;
	const period = current_period();
	frm.set_value("payroll_year", period.year);
	frm.set_value("payroll_month_name", period.month);
	set_payroll_month(frm);
}

function apply_company(frm, company) {
	if (!company || frm.doc.company) {
		return;
	}
	frm.set_value("company", company);
}

function fill_company(frm) {
	if (!frm.is_new() || frm.doc.company || frm._company_filled) {
		return Promise.resolve();
	}
	frm._company_filled = true;
	const preferred =
		frappe.defaults.get_user_default("Company") || frappe.defaults.get_default("company");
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

frappe.ui.form.on("Variable Pay", {
	setup(frm) {
		const period = current_period();
		const year_df = frappe.meta.get_docfield(frm.doctype, "payroll_year");
		const month_df = frappe.meta.get_docfield(frm.doctype, "payroll_month_name");
		if (year_df) {
			year_df.default = period.year;
		}
		if (month_df) {
			month_df.default = period.month;
		}
		frm.set_query("variable_pay_type", () => ({
			filters: { active: 1 },
		}));
	},
	onload(frm) {
		frm.set_df_property("employees", "cannot_add_rows", true);
		frm.set_df_property("employees", "cannot_delete_rows", true);
		fill_period(frm);
		fill_company(frm);
	},
	refresh(frm) {
		frm.set_df_property("payroll_month", "hidden", 1);
		frm.set_df_property("employees", "cannot_add_rows", true);
		frm.set_df_property("employees", "cannot_delete_rows", true);
		fill_period(frm);
		fill_company(frm);
		set_payroll_month(frm);
		if (!(frm.doc.employees || []).length) {
			refresh_employees(frm);
		}
	},
	company: refresh_employees,
	variable_pay_type: refresh_employees,
	payroll_year: refresh_employees,
	payroll_month_name: refresh_employees,
	validate: set_payroll_month,
});

function refresh_employees(frm) {
	set_payroll_month(frm);
	if (
		frm.doc.docstatus ||
		!frm.doc.company ||
		!frm.doc.variable_pay_type ||
		!frm.doc.payroll_year ||
		!frm.doc.payroll_month_name
	) {
		return;
	}
	const kept = (frm.doc.employees || [])
		.filter((row) => row.not_eligible)
		.map((row) => ({
			employee: row.employee,
			not_eligible: row.not_eligible,
			reason: row.reason,
		}));
	frappe.call({
		method: "hrms.payroll.doctype.variable_pay.variable_pay.preview_employees",
		args: {
			company: frm.doc.company,
			variable_pay_type: frm.doc.variable_pay_type,
			payroll_year: frm.doc.payroll_year,
			payroll_month_name: frm.doc.payroll_month_name,
			kept,
		},
		callback(r) {
			frm.clear_table("employees");
			(r.message || []).forEach((row) => frm.add_child("employees", row));
			frm.refresh_field("employees");
		},
	});
}
