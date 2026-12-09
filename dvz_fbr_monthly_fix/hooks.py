"""Do not rewrite any existing addon or user-defined salary rules at install."""

def post_init_hook(env):
    # Rule setup is intentionally explicit through the draft payslip button.
    # Payroll structures may be shared with non-Pakistan employees, so an
    # installer must not silently modify every structure in the database.
    return None
