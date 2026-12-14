import pytest
from ai_engine.collection_plan import CollectionPlan
from ai_engine.a2ui_validator import A2UIValidator
from ai_engine.catalog import get_catalog
from backend.canvas import apply_messages


@pytest.mark.parametrize("label,unit,choice,views", [
    ("Кухня", "Этап", "Укладка плитки", ["total", "gallery", "editor"]),
    ("Вокал", "Урок", "Дыхание", ["editor", "gallery"]),
])
def test_shared_choices(label, unit, choice, views):
    plan = CollectionPlan(title="Варианты", currency="₽", unit=unit, views=views, groups=[
        dict(label=group, slots=[dict(title="Начало", choices=[
            dict(title=choice, selected=True, price=100), dict(title="Резерв", selected=False)])])
        for group in (label, "Дополнительно")])
    catalog = get_catalog()
    result = A2UIValidator(catalog).validate(plan.compile(catalog.catalog_id), grounded_sources=[])
    assert result.valid, result.errors
    canvas = apply_messages({}, result.sanitized_spec["messages"])
    state = canvas["state"]
    assert canvas["components"]["root"]["children"] == views
    assert canvas["components"]["gallery"]["collection"] == canvas["components"]["editor"]["collection"]
    assert state["user"]["selection"] == "g0"
    for i, group in enumerate(state["user"]["plan"]["groups"]):
        item = state["fixed"]["items"][2*i]
        assert item["group"] == group["id"]
        assert group["slots"][0]["itemIds"] == [item["id"]]


def test_unusable_views():
    plan = CollectionPlan(title="Выбор", currency="₽", unit="Этап", views=["editor", "editor"],
                          groups=[dict(label="Раздел", slots=[dict(title="Этап")])])
    with pytest.raises(ValueError, match="distinct"):
        plan.compile("test")
