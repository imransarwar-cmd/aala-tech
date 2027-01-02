# DVZ Aala Tech CRM Dashboard — Odoo 19
Version 19.0.1.1.1 | DigitalVizta | digitalvizta.net

## Purpose
A small **read-only dashboard** based on the supplied Aala Tech V4 local-practice design: navy navigation, team workload bars, four color-coded metrics, queues, filtered inquiry table, and responsive layout. It reads **crm.lead** directly, not dvz.estimation.rfq. It creates no additional business model, sequence, record rules, database demo records, or automated writing process. All access is under the actual Odoo user and active company (including company-less shared CRM records). No impersonation or development-user switch.

## Install
1. Back up and use an Odoo 19 staging branch.
2. Extract this ZIP. Copy the single dvz_crm_dashboard folder into your existing custom addons repository; do not replace the other modules.
3. Commit/push, update Apps List, find **DVZ Aala Tech CRM Dashboard**, Install.
4. Open the CRM app; the dashboard is now the default landing action. The Dashboard menu is also first in CRM. The existing CRM Pipeline and other menus remain available. The account must already have a CRM salesperson/manager group and CRM permissions.
5. For upgrades: `odoo-bin -d DATABASE -u dvz_crm_dashboard --stop-after-init`. Restart and refresh Odoo assets if needed.

Dependencies: crm, web only. Existing dvz_crm_ext, dvz_crm_project_lines, and dvz_crm_security are respected where installed. The dashboard adapts to the actual field metadata at runtime. It does not require the estimation addons.

## R1.1 — style compilation repair and CRM landing page
The backend asset now loads plain, flattened dashboard.css instead of dashboard.scss. The previous CSS min() calls with mixed units may be interpreted by the Sass compiler as incompatible units. No dashboard SCSS is registered or included. The layout, palette, charts and demo data are retained. The native CRM root menu action is set to the Dashboard client action; all existing child menus remain.

Upgrade steps: replace the dvz_crm_dashboard folder completely (delete the obsolete dashboard.scss), push the new revision, upgrade dvz_crm_dashboard, and then regenerate frontend assets if Odoo still serves the old bundle. Use developer mode > Regenerate Assets Bundles, or restart the server and perform a module upgrade from the staging shell:
    odoo-bin -d DATABASE -u dvz_crm_dashboard --stop-after-init

The addon source and archive pass static validation; an Odoo instance is not available here for server-side asset bundle validation. If the compilation issue persists, inspect the first stylesheet filename and line in the Odoo server log or browser console.

## Demo mode and graphical preview (R1)
Open CRM > Dashboard and select **Demo data**. The dashboard switches to a self-contained practice dataset with 26 fictional records, numbered 8201-01 through 8226-01, following the supplied LOCAL-PRACTICE.html. The first four project names are Crescent Tower, Palm Offices, Atrium Hotel and West Park. These use the reference customer and display names; remaining projects and timing are invented for demonstration. Practice date is 27 December 2026, as in the source HTML. Staff names are labels only — there are no demo logins or actual CRM lead inserts. Select **Live CRM** to return to real CRM data.

Both modes have the same navy header, pale blue background, purple/green/blue/red metric cards and charts. Graphics include stacked department workload bars, a CRM stage distribution donut, and salesperson workload bars (top 5). Click a bar or stage legend to filter the inquiry register. Demo detail opens a local read-only dialog and export downloads sample CSV only; it never opens or writes a real CRM record. Live mode retains native list and export actions.

## Field mapping (one row per native CRM lead/opportunity)
| Display | CRM field |
| --- | --- |
| Quotation / project code | quotation_no; fallback CRM-ID (display only, not a new code) |
| Project | dvz_project (Char or relational) or name |
| Customer | partner_id |
| Status | dvz_status, native type, archived, or won |
| System | system_ids or dvz_system_id |
| Brand / Area | brand_ids / area_ids |
| Activity | dvz_activity_ids |
| Salesperson | user_id |
| Presales | presale_member_ids or presales_id |
| Department workload | team_id (called Presales Team in existing CRM form) |
| Inquiry / Due | inquiry_date / due_date (native date_deadline used as due fallback only if due_date does not exist) |
| Expected closing | date_deadline (the actual Expected Closing field on supplied CRM form) |
| Progress | actual stage_id name, not estimated percentages |
| Remarks | remarks |
| Daily CRM activity | activity_date_deadline |
| Recent updates | write_date |

## KPI definitions
* Today's plan: active CRM items whose native Expected Closing equals the Saudi business date, including won items scheduled today.
* Closed today: active won items (probability 100) whose date_closed lies within the Riyadh calendar day. This is NOT quotation handover or technical completion.
* Next workday: open items expected on the next Sunday–Thursday working day. Saturdays/holidays are not assumed to be working days.
* Blocked: open items in explicitly named Blocked, On Hold, Waiting, Waiting for Input or Insufficient Data CRM stages, case-insensitive. Shows a dash when no such stage exists.
* Overdue: open CRM records before today based on due_date, or date_deadline if custom due_date is not installed.
* Open: active CRM records with probability below 100. Closed/Won: active records with probability 100. Archived: inactive records, not presumed lost.
* All active: all active leads/opportunities. Cards/charts always represent current-company visible data; register filters apply to the register and report counts. Each row counts once, even with multiple systems/brands. For multi-company reporting, switch active company in Odoo.

## Features
- Dashboard, inquiry register, daily CRM activity queue, open opportunity pipeline, workload by CRM team, recent modifications, and count reports by CRM stage, salesperson or team.
- KPI and bar drill-down, search by customer/project/quotation, existing master filters, status and sort, pagination.
- Clicking a project opens its actual CRM record in a native modal. Existing user rights determine whether Odoo allows edits there. The addon itself performs no writes.
- Open list / Export opens the exact filtered native CRM list (Odoo's existing export action and permission apply).
- No access elevation, cost/margin exposure, new commercial rights, or financial estimates.

## Deliberate scope
This is a CRM dashboard addon, not the RFQ/estimation workflow engine described in the PDFs. It does not create daily check-ins, missed check-in alerts, approvals or price verification steps, revision history, lead registration routing, custom task assignments, or the 30 workflow reports requiring data that the existing CRM does not store. Recent updates are not audit logs. Monetary amounts are not included pending confirmation of financial visibility. No existing addon is modified.

## Validation
Static Python/JavaScript/XML checks, executable Node.js demo/chart checks (node tests/check_demo.mjs), and Odoo staging tests are included. The runtime here does not have an Odoo 19 server/database or working browser binary, so installation and OWL rendering must be verified on the staging instance. Run `odoo-bin -d STAGING -i dvz_crm_dashboard --test-enable --stop-after-init` on staging to execute Odoo tests.

Staging checklist:
- Check existing CRM fields with developer mode; compare dashboard rows to CRM native list.
- Test CRM manager, salesperson, team lead, presales member, and cross-company access separately. No extra counts or rows beyond native access.
- Compare the four KPI counts with CRM list filters in Saudi time; verify exact stage names for Blocked.
- Search and use all filters, report grouping and drill-down, pagination, native export, refresh, row modal, and narrow screens.
- Verify no RFQ, sequence, opportunity, task, order, or permission is created by opening the dashboard.
