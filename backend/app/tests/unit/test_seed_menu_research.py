"""seed_menu_config：research 条目在目标树与旧升级夹具中的不变量。"""
import importlib.util
import pathlib


def _loadSeedModule():
    path = pathlib.Path(__file__).resolve().parents[3] / "scripts" / "seed_menu_config.py"
    spec = importlib.util.spec_from_file_location("seed_menu_config", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_research_section_and_items_present() -> None:
    """旧升级夹具保留 section.research；目标树把两条研究项挂到 group.app.research。"""
    mod = _loadSeedModule()
    legacySections = {s["code"] for s in mod.LEGACY_SECTIONS}
    assert "section.research" in legacySections
    items = {i["path"]: i for i in mod.ITEMS if i.get("path")}
    assert "/research" in items and "/research/compare" in items
    assert items["/research"]["parent"] == "group.app.research"
    assert items["/research/compare"]["parent"] == "group.app.research"
    assert items["/research"]["legacy_parent"] == "section.research"


def test_sort_order_spacing() -> None:
    mod = _loadSeedModule()
    research = [i for i in mod.ITEMS if str(i["path"]).startswith("/research")]
    assert all(i["sort_order"] % 10 == 0 for i in research)
