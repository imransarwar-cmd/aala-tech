from . import models

def post_init_hook(env):
    p = env['ir.config_parameter'].sudo()
    if p.get_param('dvz_project_delivery_cost.scope', default=False) is False:
        p.set_param('dvz_project_delivery_cost.scope','all')
