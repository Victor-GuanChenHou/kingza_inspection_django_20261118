"""User roles.

Two Django groups are created by migration 0002:

* 編輯者 (EDITOR_GROUP): may view and change everything
* 檢視者 (VIEWER_GROUP): read only

The front end only knows two roles, "edit" and "view".
"""

EDITOR_GROUP = "編輯者"
VIEWER_GROUP = "檢視者"

ROLE_EDIT = "edit"
ROLE_VIEW = "view"


def role_of(user):
    """Return "edit", "view" or None (no access) for a logged-in user."""
    if not user.is_authenticated or not user.is_active:
        return None
    if user.has_perm("inspection.change_item"):
        return ROLE_EDIT
    if user.has_perm("inspection.view_item"):
        return ROLE_VIEW
    return None


def display_name(user):
    """Name written to the audit log. Chinese full names go in first_name."""
    full = f"{user.last_name}{user.first_name}".strip()
    return full or user.get_username()
