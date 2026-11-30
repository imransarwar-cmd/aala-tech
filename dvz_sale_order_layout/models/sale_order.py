from copy import deepcopy

from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    dvz_analytic_code_display = fields.Char(
        string="Analytic Code",
        compute="_compute_dvz_analytic_code_display",
        help="Displays the code/name of the analytic account already linked to this Sales Order or its linked project.",
    )

    def _dvz_find_analytic_account(self):
        """Resolve only an existing typed analytic-account relation; never create or guess one."""
        self.ensure_one()
        analytic_model = self.env["account.analytic.account"]
        candidate_fields = (
            "analytic_account_id",
            "account_id",
            "analytic_id",
        )
        for field_name in candidate_fields:
            field = self._fields.get(field_name)
            if (
                field
                and field.type == "many2one"
                and field.comodel_name == "account.analytic.account"
            ):
                account = self[field_name]
                if account:
                    return account

        # If the SO has a single linked project, reuse its existing analytic link.
        project_fields = ("project_id",)
        for field_name in project_fields:
            field = self._fields.get(field_name)
            if field and field.type == "many2one" and field.comodel_name == "project.project":
                project = self[field_name]
                if project:
                    for analytic_field in ("account_id", "analytic_account_id"):
                        pfield = project._fields.get(analytic_field)
                        if (
                            pfield
                            and pfield.type == "many2one"
                            and pfield.comodel_name == "account.analytic.account"
                        ):
                            account = project[analytic_field]
                            if account:
                                return account
        return analytic_model.browse()

    def _compute_dvz_analytic_code_display(self):
        for order in self:
            account = order._dvz_find_analytic_account()
            if not account:
                order.dvz_analytic_code_display = False
                continue
            # Prefer an actual code field if installed; otherwise the analytic account name
            # is the visible identifier in standard Odoo analytic-account setups.
            if "code" in account._fields and account.code:
                order.dvz_analytic_code_display = account.code
            else:
                order.dvz_analytic_code_display = account.name

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type not in ("form", "list", "tree"):
            return arch, view
        arch = deepcopy(arch)

        # Rename the displayed label only. The underlying amount_untaxed value
        # and all accounting computations remain untouched.
        for node in arch.xpath(".//field[@name='amount_untaxed']"):
            node.set("string", "VAT")

        # Replace the old Project Code display in both form and list architectures.
        for old_project_code in arch.xpath(".//field[@name='dvz_project_code']"):
            parent = old_project_code.getparent()
            if parent is not None:
                parent.remove(old_project_code)

        if view_type == "form":
            # The original dvz_sale_project_naming module defines Department as
            # sale.order.dvz_division_id (Many2one) and the System field as "system".
            # Preserve that existing field and position it immediately before System.
            from lxml import etree

            department_field = (
                "dvz_department_ids"
                if "dvz_department_ids" in self._fields
                else "dvz_division_id"
            )
            # Remove only the alternative/obsolete department field from the final view.
            alternative_field = (
                "dvz_division_id"
                if department_field == "dvz_department_ids"
                else "dvz_department_ids"
            )
            for old_node in arch.xpath(".//field[@name='%s']" % alternative_field):
                old_parent = old_node.getparent()
                if old_parent is not None:
                    old_parent.remove(old_node)

            department_nodes = arch.xpath(
                ".//field[@name='%s']" % department_field
            )
            department_node = department_nodes[0] if department_nodes else etree.Element(
                "field",
                name=department_field,
                string="Department",
                widget="many2many_tags" if department_field == "dvz_department_ids" else "many2one",
            )
            for duplicate in department_nodes[1:]:
                duplicate_parent = duplicate.getparent()
                if duplicate_parent is not None:
                    duplicate_parent.remove(duplicate)

            current_parent = department_node.getparent()
            if current_parent is not None:
                current_parent.remove(department_node)

            # Actual System field in dvz_sale_project_naming is named "system".
            system_nodes = arch.xpath(".//field[@name='system']")
            if system_nodes:
                system_node = system_nodes[0]
                system_parent = system_node.getparent()
                system_parent.insert(
                    list(system_parent).index(system_node),
                    department_node,
                )
            else:
                # Safe fallback if a customization removed the System field.
                user_nodes = arch.xpath(".//field[@name='user_id']")
                if user_nodes:
                    user_node = user_nodes[0]
                    user_parent = user_node.getparent()
                    user_parent.insert(
                        list(user_parent).index(user_node) + 1,
                        department_node,
                    )

        if view_type in ("list", "tree"):
            # This runs for BOTH Quotations and Sales Orders because both use
            # the sale.order model. Keep the standard form view unchanged.
            from lxml import etree
            import logging

            logger = logging.getLogger(__name__)
            root = arch if arch.tag in ("list", "tree") else next(
                iter(arch.xpath(".//list | .//tree")), None
            )
            if root is None:
                return arch, view

            # Remove ONLY the obsolete list columns (not the underlying data).
            # Also remove older copies of the new columns so they are inserted
            # exactly once with consistent optional-column settings.
            old_and_duplicate = (
                "dvz_brand_id", "dvz_area", "dvz_area_id", "dvz_area_ids",
                "system", "dvz_project_code", "dvz_division_id",
                "dvz_analytic_code_display", "dvz_department_ids",
                "dvz_system_ids", "brand_ids", "Area_ids", "area_ids",
            )
            for field_name in old_and_duplicate:
                for node in root.xpath(".//field[@name='%s']" % field_name):
                    parent = node.getparent()
                    if parent is not None:
                        parent.remove(node)

            # Use real fields from the installed sale.order model. Do not
            # invent fields: show a warning if a required field is unavailable.
            def available_field(*candidates):
                for candidate in candidates:
                    if candidate in self._fields:
                        return candidate
                logger.warning(
                    "Sale list column unavailable: none of %s exists on sale.order",
                    candidates,
                )
                return None

            columns = (
                ("dvz_analytic_code_display", "Analytic Code", "show"),
                (available_field("dvz_department_ids", "dvz_division_id"), "Department", "show"),
                (available_field("dvz_system_ids"), "System", "show"),
                (available_field("brand_ids"), "Brand", "hide"),
                (available_field("Area_ids", "area_ids"), "Area", "hide"),
            )

            # Main list root directly owns columns. Add after Salesperson when
            # available, otherwise after Order Reference, otherwise at the end.
            anchor = next(
                (node for name in ("user_id", "name")
                 for node in root.xpath("./field[@name='%s']" % name)),
                None,
            )
            position = list(root).index(anchor) + 1 if anchor is not None else len(root)

            for field_name, label, visibility in columns:
                if not field_name or field_name not in self._fields:
                    continue
                field = self._fields[field_name]
                attrs = {"name": field_name, "string": label, "optional": visibility}
                if field.type == "many2many":
                    attrs["widget"] = "many2many_tags"
                root.insert(position, etree.Element("field", **attrs))
                position += 1

            # Keep the requested date columns available in Show/Hide.
            for field_name, label in (
                ("create_date", "Creation Date"),
                ("date_order", "SO Date"),
                ("validity_date", "Expiration Date"),
            ):
                if field_name not in self._fields:
                    continue
                nodes = root.xpath("./field[@name='%s']" % field_name)
                if nodes:
                    for duplicate in nodes[1:]:
                        root.remove(duplicate)
                    node = nodes[0]
                    node.set("string", label)
                    node.set("optional", "hide")
                else:
                    root.append(etree.Element(
                        "field", name=field_name, string=label, optional="hide"
                    ))

            for node in root.xpath("./field[@name='amount_untaxed']"):
                node.set("string", "VAT")
                node.set("optional", "hide")

        return arch, view
