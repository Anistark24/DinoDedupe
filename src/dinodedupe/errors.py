class UserError(Exception):
    """A problem the user can fix (bad setting, unknown folder, ...). The CLI shows
    its message without a traceback."""
