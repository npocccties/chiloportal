from django import template

from .. import admin_menu

register = template.Library()


@register.simple_tag
def menu_entry(opts, add=False):
    """画面（モデル）に当たるメニューの項目。{"entry": …, "group": …} か None。"""
    if opts is None:
        return None
    entry, group = admin_menu.find_entry(opts.app_label, opts.model_name, add=bool(add))
    if entry is None:
        return None
    return {"entry": entry, "group": group}


@register.filter
def menu_current(model, path):
    """メニューの項目が、今開いている画面か。"""
    url = model.get("admin_url")
    if not url:
        return False
    if model.get("is_add_entry"):
        return path == url
    if model.get("add_path") and path == model["add_path"]:
        return False
    return path.startswith(url)
