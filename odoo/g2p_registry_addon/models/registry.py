from odoo import fields, models


class G2PRegistry(models.AbstractModel):
    _name = "g2p.registry"
    _description = "Abstract G2P Registry"

    # Not part of the DCI spec. Usable with the DB connector only.
    internal_record_id = fields.Char(string="Internal Record ID")

    def _cron_refresh_registry_link(self):
        # Does nothing unless sql/link_registry_db.sql was run on this database.
        self.env.cr.execute("SELECT to_regprocedure('registry_link.refresh()')")
        if self.env.cr.fetchone()[0]:
            self.env.cr.execute("SELECT registry_link.refresh()")

    def action_open_view(self):
        return {
            "type": "ir.actions.act_window",
            "name": "View Registry Record",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
            "flags": {"mode": "readonly"},
        }
