from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import api, fields, models
from odoo.exceptions import AccessError
from odoo.osv import expression


class CrmLead(models.Model):
    _inherit = "crm.lead"

    @api.model
    def _dvz_dashboard_scope(self):
        # Never replace existing CRM rules or read through sudo.
        if not self.env.user.has_group("base.group_user"):
            raise AccessError("This dashboard is for internal CRM users.")
        self.check_access("read")
        return self.with_context(active_test=False, tz="Asia/Riyadh"), [
            "|", ("company_id", "=", self.env.company.id), ("company_id", "=", False)
        ]

    @api.model
    def dvz_dashboard_snapshot(self, options=None):
        M, scope = self._dvz_dashboard_scope()
        opts = options if isinstance(options, dict) else {}
        accessible = M.fields_get()
        has = lambda key: key in accessible
        day = fields.Date.context_today(M)
        nxt = day + timedelta(days=1)
        # Saudi standard work week: Sun–Thu. No calendar overrides guessed.
        while nxt.weekday() in (4, 5):
            nxt += timedelta(days=1)
        zone = ZoneInfo("Asia/Riyadh")
        UTC = ZoneInfo("UTC")
        def boundary(d):
            return datetime.combine(d, time.min, zone).astimezone(UTC).replace(tzinfo=None)
        start, end = boundary(day), boundary(day + timedelta(days=1))
        date_field = "date_deadline"
        due_field = "due_date" if has("due_date") else "date_deadline"
        open_domain = [("active", "=", True), ("probability", "<", 100)]
        won_domain = [("active", "=", True), ("probability", "=", 100)]
        visible = [("active", "=", True)]
        blocked_names = ["blocked", "on hold", "waiting", "waiting for input", "insufficient data"]
        stage_domain = expression.OR([[("name", "=ilike", name)] for name in blocked_names])
        blocked_ids = self.env["crm.stage"].search(stage_domain).ids
        blocked_domain = open_domain + [("stage_id", "in", blocked_ids)]
        conditions = {
            "all": visible,
            "open": open_domain,
            "plan": visible + [(date_field, "=", day)],
            "closed_today": won_domain + [("date_closed", ">=", start), ("date_closed", "<", end)],
            "next": open_domain + [(date_field, "=", nxt)],
            "blocked": blocked_domain,
            "overdue": open_domain + [(due_field, "<", day)],
            "unassigned": open_domain + [("user_id", "=", False)],
            "won": won_domain,
            "archived": [("active", "=", False)],
            "my": open_domain + [("user_id", "=", self.env.uid)],
            "pipeline": open_domain + [("type", "=", "opportunity")],
        }
        if has("activity_date_deadline"):
            conditions["followup"] = open_domain + [("activity_date_deadline", "<=", day)]
        def count(domain):
            return M.search_count(expression.AND([scope, domain]))
        cards = [
            {"key": "plan", "label": "Today's plan", "value": count(conditions["plan"]),
             "sub": "Expected closing today", "tone": "purple", "icon": "fa-calendar"},
            {"key": "closed_today", "label": "Closed today", "value": count(conditions["closed_today"]),
             "sub": "Won in Saudi business day", "tone": "green", "icon": "fa-check-circle"},
            {"key": "next", "label": "Next workday", "value": count(conditions["next"]),
             "sub": nxt.isoformat(), "tone": "blue", "icon": "fa-calendar-o"},
            {"key": "blocked", "label": "Blocked", "value": count(blocked_domain) if blocked_ids else None,
             "sub": "Blocked / waiting CRM stages" if blocked_ids else "No matching CRM stage", "tone": "red", "icon": "fa-exclamation-circle"},
        ]
        queues = [
            {"key": k, "label": label, "count": count(conditions[k])}
            for k, label in [
                ("open", "Open inquiries"), ("overdue", "Overdue"),
                ("unassigned", "Unassigned salesperson"), ("followup", "Follow-ups due"),
                ("won", "Won")
            ] if k in conditions
        ]
        # CRM team is the existing Presales Team on the customized CRM form.
        # Aggregate native lead records once (not one row per product line).
        grouped = {}
        bins = [
            [(date_field, "<=", day)],
            [(date_field, "=", nxt)],
            ["|", (date_field, "=", False), (date_field, ">", day), (date_field, "!=", nxt)],
        ]
        for idx, part in enumerate(bins):
            domain = expression.AND([scope, open_domain, part])
            for team, qty in M._read_group(domain, ["team_id"], ["__count"]):
                key = team.id or 0
                item = grouped.setdefault(key, {
                    "id": key, "label": team.display_name if team else "Unassigned team",
                    "parts": [0, 0, 0], "count": 0,
                })
                item["parts"][idx] = qty
                item["count"] += qty
        workload = sorted(grouped.values(), key=lambda v: (-v["count"], v["label"]))
        maximum = max([1] + [r["count"] for r in workload])
        for item in workload:
            item["widths"] = [round(100 * n / maximum, 2) for n in item["parts"]]

        key = opts.get("filter", "all")
        if not isinstance(key, str) or key not in conditions:
            key = "all"
        domain = expression.AND([scope, conditions[key]])
        filter_fields = {"team": "team_id", "sales": "user_id", "stage": "stage_id",
                         "system": "system_ids" if has("system_ids") else "dvz_system_id",
                         "brand": "brand_ids", "area": "area_ids",
                         "presales": "presale_member_ids" if has("presale_member_ids") else "presales_id"}
        for ui, field in filter_fields.items():
            value = opts.get(ui)
            if has(field) and type(value) is int and value >= 0:
                domain = expression.AND([domain, [(field, "=", value or False)]])
        query = opts.get("query")
        if isinstance(query, str) and query.strip():
            q = query.strip()[:150]
            search_fields = ["name", "partner_id.name", "user_id.name", "team_id.name"]
            for field in ["quotation_no", "remarks", "po_ref"]:
                if has(field):
                    search_fields.append(field)
            if has("dvz_project"):
                search_fields.append("dvz_project" if accessible["dvz_project"]["type"] == "char" else "dvz_project.name")
            domain = expression.AND([domain, expression.OR([[(f, "ilike", q)] for f in search_fields])])
        sort = opts.get("sort")
        order = {
            "recent": "write_date desc, id desc", "inquiry": "create_date desc, id desc",
            "closing": "date_deadline asc, id desc", "due": due_field + " asc, id desc",
        }.get(sort if isinstance(sort, str) else "", "write_date desc, id desc")
        offset = opts.get("offset", 0)
        offset = offset if type(offset) is int and offset >= 0 else 0
        page_size = 25
        total = M.search_count(domain)
        offset = min(offset, max(0, ((total - 1) // page_size) * page_size))
        wanted = [
            "name", "partner_id", "team_id", "user_id", "stage_id", "type", "active",
            "probability", "date_deadline", "date_closed", "create_date", "write_date",
            "company_id", "quotation_no", "dvz_project", "system_ids", "dvz_system_id",
            "dvz_activity_ids", "presale_member_ids", "presales_id", "brand_ids",
            "area_ids", "inquiry_date", "due_date", "remarks", "dvz_status",
            "activity_date_deadline",
        ]
        names = [n for n in wanted if has(n)]
        # No margin, cost, revenue or other commercial amounts added to access.
        raw = M.search_read(domain, names, offset=offset, limit=page_size, order=order)
        labels_cache = {}
        rel_fields = [n for n in names if accessible[n]["type"] in ("many2many", "one2many")]
        for fld in rel_fields:
            rel = self.env[accessible[fld]["relation"]]
            ids = list({i for row in raw for i in row.get(fld, [])})
            if ids and rel.has_access("read"):
                labels_cache[fld] = {
                    r["id"]: r["display_name"]
                    for r in rel.search_read([("id", "in", ids)], ["display_name"])
                }
            else:
                labels_cache[fld] = {}
        def label(row, fld):
            v = row.get(fld)
            if not v:
                return ""
            typ = accessible.get(fld, {}).get("type")
            if typ == "many2one":
                return v[1]
            if typ in ("many2many", "one2many"):
                return ", ".join(labels_cache.get(fld, {}).get(i, "") for i in v if i in labels_cache.get(fld, {}))
            if typ == "selection":
                return dict(accessible[fld].get("selection", [])).get(v, v)
            return str(v)
        def datestr(value):
            return str(value)[:10] if value else ""
        rows = []
        for r in raw:
            won = r.get("probability") == 100 and r.get("active")
            rows.append({
                "id": r["id"], "code": r.get("quotation_no") or "CRM-" + str(r["id"]),
                "customer": label(r, "partner_id"), "project": label(r, "dvz_project") or r["name"],
                "title": r["name"], "status": "Archived" if not r["active"] else "Won" if won else label(r, "dvz_status") or label(r, "type"),
                "system": label(r, "system_ids") or label(r, "dvz_system_id"),
                "brand": label(r, "brand_ids"), "area": label(r, "area_ids"),
                "activity": label(r, "dvz_activity_ids"), "sales": label(r, "user_id"),
                "presales": label(r, "presale_member_ids") or label(r, "presales_id"),
                "team": label(r, "team_id"), "stage": label(r, "stage_id"),
                "inquiry": datestr(r.get("inquiry_date")), "due": datestr(r.get(due_field)),
                "closing": datestr(r.get(date_field)), "updated": datestr(r.get("write_date")),
                "followup": datestr(r.get("activity_date_deadline")),
                "remarks": (r.get("remarks") or "")[:500],
                "next": datestr(r.get(date_field)) == nxt.isoformat() and r["active"] and not won,
                "overdue": bool(r.get(due_field) and datestr(r[due_field]) < day.isoformat() and r["active"] and not won),
                "archived": not r["active"],
            })
        # Dropdowns use only IDs encountered in readable CRM records,
        # not a full company employee or customer directory.
        choices = {}
        # Prefetch only relation fields, once for all current-company visible
        # leads. Avoid an N+1 count query for every employee, brand or system.
        many_fields = [f for f in filter_fields.values() if has(f) and accessible[f]["type"] == "many2many"
                       and self.env[accessible[f]["relation"]].has_access("read")]
        relation_ids = {}
        if many_fields:
            records = M.search_fetch(expression.AND([scope, visible]), list(set(many_fields)))
            for fld in many_fields:
                relation_ids[fld] = records.mapped(fld).ids
        for ui, fld in filter_fields.items():
            if not has(fld):
                continue
            f = accessible[fld]
            source = self.env[f["relation"]]
            if not source.has_access("read"):
                continue
            if f["type"] == "many2one":
                buckets = M._read_group(expression.AND([scope, visible]), [fld], ["__count"])
                ids = [rec.id for rec, n in buckets if rec]
            else:
                ids = relation_ids.get(fld, [])
            choices[ui] = [{"id": a["id"], "label": a["display_name"]}
                           for a in source.search_read([("id", "in", ids)], ["display_name"], order="display_name")]
        summary = {}
        for fld, title in (("stage_id", "CRM stage"), ("user_id", "Salesperson"), ("team_id", "Presales team")):
            if has(fld):
                summary[fld] = {"label": title, "rows": [
                    {"id": rec.id or 0, "label": rec.display_name if rec else "Unassigned", "count": n}
                    for rec, n in M._read_group(domain, [fld], ["__count"])
                ]}
        # Graphs use the same visible CRM records and scope as their card totals,
        # not just the currently displayed page or the sample data.
        charts = {}
        for key, field, base in (("stage", "stage_id", visible), ("sales", "user_id", open_domain)):
            if has(field):
                charts[key] = [
                    {"id": rec.id or 0, "label": rec.display_name if rec else "Unassigned", "count": qty}
                    for rec, qty in M._read_group(expression.AND([scope, base]), [field], ["__count"])
                ]
        # Client actions need serializable ISO date domain values.
        def wire(term):
            if isinstance(term, (list, tuple)):
                return [wire(v) for v in term]
            if isinstance(term, datetime):
                return fields.Datetime.to_string(term)
            if isinstance(term, type(day)):
                return fields.Date.to_string(term)
            return term
        return {
            "summary": summary, "charts": charts,
            "user": self.env.user.name, "company": self.env.company.display_name,
            "today": day.isoformat(), "next_day": nxt.isoformat(),
            "cards": cards, "queues": queues, "workload": workload, "rows": rows,
            "options": choices, "total": total, "offset": offset, "limit": page_size,
            "filter": key, "domain": wire(domain), "open_count": count(open_domain),
            "can_followup": has("activity_date_deadline"),
        }
