// Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
// License: GNU General Public License v3. See license.txt

frappe.listview_settings["Payroll Award"] = {
	onload(listview) {
		const original_refresh = listview.refresh.bind(listview);
		const original_render_list = listview.render_list.bind(listview);
		listview.render_list = () => {
			if (listview._showing_award_members) {
				original_render_list();
				return;
			}
			render_award_groups(listview);
		};
		listview.refresh = () => {
			if (listview._showing_award_members) {
				ensure_back_button(listview);
				return original_refresh();
			}
			remove_back_button(listview);
			return render_award_groups(listview);
		};
	},
};

function ensure_back_button(listview) {
	const actions = listview.page.custom_actions;
	if (!actions || !actions.length || actions.find(".award-group-back").length) {
		return;
	}
	listview.page
		.add_inner_button(__("All variable pay"), () => {
			listview._showing_award_members = false;
			listview.filter_area.clear();
		})
		.addClass("award-group-back");
}

function remove_back_button(listview) {
	const actions = listview.page.custom_actions;
	if (!actions || !actions.length) {
		return;
	}
	actions.find(".award-group-back").closest(".inner-group-button, .custom-btn-group").remove();
	actions.find(".award-group-back").remove();
}

function render_award_groups(listview) {
	listview.$result.find(".list-row-container, .list-row-head").remove();
	listview.$paging_area && listview.$paging_area.hide();
	listview.$no_result && listview.$no_result.hide();
	return frappe
		.call({
			method: "hrms.payroll.doctype.payroll_award.payroll_award.get_award_groups",
		})
		.then((r) => {
			const groups = r.message || [];
			if (!groups.length) {
				listview.$result.append(
					`<div class="list-row-container"><div class="list-row text-muted">${__(
						"No payroll awards"
					)}</div></div>`
				);
				return;
			}
			listview.$result.append(`
				<div class="list-row-container list-row-head">
					<div class="level list-row">
						<div class="level-left">
							<span class="level-item list-row-col ellipsis" style="flex: 2">${__("Variable pay")}</span>
							<span class="level-item list-row-col ellipsis">${__("Payroll Month")}</span>
							<span class="level-item list-row-col ellipsis">${__("Employees")}</span>
							<span class="level-item list-row-col ellipsis">${__("Status")}</span>
						</div>
					</div>
				</div>
			`);
			const colors = { Submitted: "green", Draft: "gray", Mixed: "orange" };
			groups.forEach((group) => {
				const $row = $(`
					<div class="list-row-container">
						<div class="level list-row" style="cursor: pointer">
							<div class="level-left ellipsis">
								<span class="level-item list-row-col ellipsis bold" style="flex: 2">${frappe.utils.escape_html(
									group.label || ""
								)}</span>
								<span class="level-item list-row-col ellipsis">${frappe.utils.escape_html(
									group.month_label || ""
								)}</span>
								<span class="level-item list-row-col ellipsis">${group.employees}</span>
								<span class="level-item list-row-col ellipsis">
									<span class="indicator-pill ${colors[group.status] || "gray"}">${__(group.status)}</span>
								</span>
							</div>
						</div>
					</div>
				`);
				$row.on("click", () => open_award_group(listview, group));
				listview.$result.append($row);
			});
		});
}

function open_award_group(listview, group) {
	listview._showing_award_members = true;
	listview.filter_area.clear(false).then(() => {
		listview.filter_area.add([
			["Payroll Award", "payroll_month", "=", group.payroll_month],
			["Payroll Award", "award_type", "=", group.award_type],
		]);
	});
}
