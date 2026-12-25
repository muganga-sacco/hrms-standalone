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
		if (frm._vp_review_name !== frm.doc.name) {
			frm._vp_review_name = frm.doc.name;
			frm._vp_review_rows = null;
		}
		frm.set_df_property("payroll_month", "hidden", 1);
		const grid = frm.fields_dict.employees && frm.fields_dict.employees.grid;
		if (grid) {
			grid.update_docfield_property("gross_salary", "label", __("Basic salary"));
			grid.update_docfield_property("gross_bonus", "label", __("Gross bonus"));
		}
		frm.set_df_property("employees", "label", __("Eligible"));
		frm.set_df_property("employees", "cannot_add_rows", true);
		frm.set_df_property("employees", "cannot_delete_rows", true);
		fill_period(frm);
		fill_company(frm);
		set_payroll_month(frm);
		if (frm.is_new() && !frm.doc.docstatus) {
			refresh_employees(frm);
		} else if (!frm.doc.docstatus) {
			load_employees(frm);
		} else {
			show_eligibility(frm);
		}
	},
	company: refresh_employees,
	variable_pay_type: refresh_employees,
	payroll_year: refresh_employees,
	payroll_month_name: refresh_employees,
	validate: set_payroll_month,
});

frappe.ui.form.on("Variable Pay Employee", {
	form_render(frm, cdt, cdn) {
		add_move_button(frm, cdt, cdn);
		show_reason_field(frm, cdt, cdn);
	},
	not_eligible(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.not_eligible && !(row.reason || "").trim()) {
			frappe.model.set_value(cdt, cdn, "not_eligible", 0);
			ask_exclusion(frm, row.employee);
			return;
		}
		show_eligibility(frm);
	},
	reason(frm) {
		show_eligibility(frm);
	},
});

function show_reason_field(frm, cdt, cdn) {
	const grid = frm.fields_dict.employees && frm.fields_dict.employees.grid;
	const grid_row = grid && grid.grid_rows_by_docname && grid.grid_rows_by_docname[cdn];
	const field = grid_row && grid_row.grid_form && grid_row.grid_form.fields_dict.reason;
	if (!field || frm.doc.docstatus || !can_mark_not_eligible(frm)) {
		return;
	}
	field.df.hidden = 0;
	field.$wrapper.removeClass("hide-control").show();
	field.refresh();
}

function add_move_button(frm, cdt, cdn) {
	const grid = frm.fields_dict.employees && frm.fields_dict.employees.grid;
	const grid_row = grid && grid.grid_rows_by_docname && grid.grid_rows_by_docname[cdn];
	if (!grid_row || !grid_row.grid_form || frm.doc.docstatus) {
		return;
	}
	const actions = grid_row.grid_form.wrapper.find(".grid-header-toolbar .row-actions");
	if (!actions.length || actions.find(".vp-move-not-eligible").length) {
		return;
	}
	const button = $(
		`<button class="btn btn-primary btn-sm pull-right vp-move-not-eligible">${__(
			"Move to Not eligible"
		)}</button>`
	);
	button.on("click", (event) => {
		event.preventDefault();
		event.stopPropagation();
		commit_exclusion(frm, cdt, cdn);
		return false;
	});
	actions.prepend(button);
	grid_row.grid_form.wrapper.find(".grid-form-heading, .grid-footer-toolbar").on("click.vp", () => {
		setTimeout(() => show_eligibility(frm), 0);
	});
}

function can_mark_not_eligible(frm) {
	return !!(frm && frm.perm && frm.perm[0] && frm.perm[0].write);
}

function ask_exclusion(frm, employee) {
	if (!can_mark_not_eligible(frm)) {
		return;
	}
	if (frm.doc.docstatus) {
		frappe.msgprint(__("Cancel this Variable Pay first. Then mark the employee Not eligible and write the reason."));
		return;
	}
	frappe.prompt(
		[
			{
				fieldname: "reason",
				fieldtype: "Small Text",
				label: __("Reason"),
				reqd: 1,
			},
		],
		(values) => move_to_not_eligible(frm, employee, values.reason),
		__("Not eligible"),
		__("Move")
	);
}

function move_to_not_eligible(frm, employee, reason) {
	reason = (reason || "").trim();
	if (!reason) {
		frappe.msgprint(__("Write a reason, then this employee moves to Not eligible."));
		return;
	}
	let row = (frm.doc.employees || []).find((item) => item.employee === employee);
	if (!row) {
		frappe.msgprint(__("This employee is not on the list."));
		return;
	}
	frappe.model.set_value(row.doctype, row.name, "reason", reason);
	frappe.model.set_value(row.doctype, row.name, "not_eligible", 1).then(() => {
		frm._vp_review_rows = null;
		show_eligibility(frm);
		frm.save();
	});
}

function commit_exclusion(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	if (frm.doc.docstatus) {
		frappe.msgprint(__("Cancel this Variable Pay first. Then mark the employee Not eligible and write the reason."));
		return;
	}
	if (!(row.reason || "").trim()) {
		ask_exclusion(frm, row.employee);
		return;
	}
	const finish = () => {
		const grid = frm.fields_dict.employees.grid;
		const grid_row = grid.grid_rows_by_docname[cdn];
		if (grid_row) {
			grid_row.toggle_view(false);
		}
		show_eligibility(frm);
		frm.save();
	};
	if (!cint(row.not_eligible)) {
		frappe.model.set_value(cdt, cdn, "not_eligible", 1).then(finish);
		return;
	}
	finish();
}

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
	if (frm.is_new()) {
		open_existing(frm);
		return;
	}
	load_employees(frm);
}

function open_existing(frm) {
	if (frm._opening_existing) {
		return;
	}
	frm._opening_existing = true;
	frappe.db
		.get_list("Variable Pay", {
			filters: {
				company: frm.doc.company,
				variable_pay_type: frm.doc.variable_pay_type,
				payroll_year: frm.doc.payroll_year,
				payroll_month_name: frm.doc.payroll_month_name,
				docstatus: ["<", 2],
			},
			fields: ["name", "docstatus"],
			limit: 1,
		})
		.then((rows) => {
			const existing = rows && rows[0];
			if (!existing) {
				frm._opening_existing = false;
				load_employees(frm);
				return;
			}
			const submitted = cint(existing.docstatus) === 1;
			frappe.show_alert({
				message: submitted
					? __("{0} is already submitted. Cancel it before changing who is paid.", [
							existing.name,
					  ])
					: __("Opening {0}.", [existing.name]),
				indicator: "orange",
			});
			frappe.set_route("Form", "Variable Pay", existing.name);
		})
		.catch(() => {
			frm._opening_existing = false;
		});
}

function load_employees(frm) {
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
			show_eligibility(frm);
		},
	});
}

function show_eligibility(frm) {
	const grid = frm.fields_dict.employees && frm.fields_dict.employees.grid;
	if (!grid) {
		return;
	}
	(grid.grid_rows || []).forEach((grid_row) => {
		if (!grid_row.wrapper || !grid_row.doc) {
			return;
		}
		const editing = grid_row.wrapper.hasClass("grid-row-open");
		grid_row.wrapper.toggle(editing || !is_blocked(grid_row.doc));
	});
	if (frm.doc.docstatus && !frm._vp_review_rows) {
		load_submitted_review(frm);
		return;
	}
	const rows = frm._vp_review_rows || frm.doc.employees || [];
	const eligible = rows.filter((row) => !is_blocked(row));
	const blocked = rows.filter((row) => is_blocked(row));
	let host = grid.wrapper.find(".vp-eligibility-report");
	if (!host.length) {
		host = $(`<div class="vp-eligibility-report"></div>`);
		grid.wrapper.prepend(host);
	}
	host.html(`
		<div class="vp-eligibility-col">
			<div class="vp-eligibility-title">${__("Eligible")} (${eligible.length})</div>
			${eligibility_table(eligible, false, frm)}
		</div>
		<div class="vp-eligibility-col">
			<div class="vp-eligibility-title">
				<span>${__("Not eligible")} (${blocked.length})</span>
				<button type="button" class="btn btn-default btn-xs vp-export-not-eligible">${__(
					"Export Excel"
				)}</button>
			</div>
			${eligibility_table(blocked, true, frm)}
		</div>
	`);
	host.find(".vp-export-not-eligible").on("click", (event) => {
		event.preventDefault();
		event.stopPropagation();
		export_not_eligible(frm, blocked);
	});
	host.find(".vp-mark-not-eligible").on("click", (event) => {
		event.preventDefault();
		event.stopPropagation();
		ask_exclusion(frm, $(event.currentTarget).attr("data-employee"));
	});
	if (!frm._vp_eligibility_style) {
		frm._vp_eligibility_style = true;
		$("head").append(`<style>
			.vp-eligibility-report { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin: 0 0 12px; }
			.vp-eligibility-col { border: 1px solid var(--border-color, #d1d8dd); border-radius: 6px; overflow: auto; max-height: 280px; }
			.vp-eligibility-title { font-weight: 600; padding: 8px 10px; background: var(--bg-light-gray, #f4f5f6); display: flex; align-items: center; justify-content: space-between; gap: 8px; }
			.vp-eligibility-col table { width: 100%; border-collapse: collapse; font-size: 12px; }
			.vp-eligibility-col th, .vp-eligibility-col td { padding: 4px 8px; border-top: 1px solid var(--border-color, #e8e8e8); text-align: left; white-space: nowrap; }
			.vp-eligibility-col td.num { text-align: right; }
			@media (max-width: 900px) { .vp-eligibility-report { grid-template-columns: 1fr; } }
		</style>`);
	}
}

function export_not_eligible(frm, blocked) {
	if (!blocked.length) {
		frappe.msgprint(__("No one is not eligible."));
		return;
	}
	const kept = blocked.map((row) => ({
		employee: row.employee,
		not_eligible: 1,
		reason: row.reason,
	}));
	open_url_post("/api/method/hrms.payroll.doctype.variable_pay.variable_pay.export_not_eligible", {
		company: frm.doc.company,
		variable_pay_type: frm.doc.variable_pay_type,
		payroll_year: frm.doc.payroll_year,
		payroll_month_name: frm.doc.payroll_month_name,
		kept,
	});
}

function load_submitted_review(frm) {
	if (frm._vp_review_loading) {
		return;
	}
	frm._vp_review_loading = true;
	const saved = frm.doc.employees || [];
	const kept = saved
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
			frm._vp_review_loading = false;
			const saved_by_employee = {};
			saved.forEach((row) => {
				saved_by_employee[row.employee] = row;
			});
			frm._vp_review_rows = (r.message || []).map((row) => saved_by_employee[row.employee] || row);
			show_eligibility(frm);
		},
		error() {
			frm._vp_review_loading = false;
			frm._vp_review_rows = saved;
			show_eligibility(frm);
		},
	});
}

function is_blocked(row) {
	return cint(row.not_eligible) && !!(row.reason || "").trim();
}

function eligibility_table(rows, show_reason, frm) {
	if (!rows.length) {
		return `<div style="padding: 10px; color: var(--text-muted, #6c757d);">${__("None")}</div>`;
	}
	const can_mark = !show_reason && can_mark_not_eligible(frm);
	const head = show_reason
		? `<th>${__("Employee")}</th><th>${__("Score")}</th><th>${__("Basic salary")}</th><th>${__("Reason")}</th>`
		: `<th>${__("Employee")}</th><th>${__("Months")}</th><th>${__("Score")}</th><th>${__("Basic salary")}</th><th>${__("Gross bonus")}</th>${
				can_mark ? `<th></th>` : ""
		  }`;
	const body = rows
		.map((row) => {
			const name = frappe.utils.escape_html(row.employee_name || row.employee || "");
			if (show_reason) {
				return `<tr><td>${name}</td><td class="num">${fmt_num(row.performance_score)}</td><td class="num">${fmt_num(row.gross_salary)}</td><td>${frappe.utils.escape_html(row.reason || "")}</td></tr>`;
			}
			const action = can_mark
				? `<td><button type="button" class="btn btn-default btn-xs vp-mark-not-eligible" data-employee="${frappe.utils.escape_html(
						row.employee || ""
				  )}">${__("Not eligible")}</button></td>`
				: "";
			return `<tr><td>${name}</td><td class="num">${fmt_num(row.months_in_company)}</td><td class="num">${fmt_num(row.performance_score)}</td><td class="num">${fmt_num(row.gross_salary)}</td><td class="num">${fmt_num(row.gross_bonus)}</td>${action}</tr>`;
		})
		.join("");
	return `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

function fmt_num(val) {
	const n = parseFloat(val);
	if (!n) {
		return "0";
	}
	return n.toLocaleString("en-US", { maximumFractionDigits: 0 });
}
