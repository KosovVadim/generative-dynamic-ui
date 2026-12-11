import pytest

from ai_engine.catalog import get_catalog
from backend.domain import Problem
from backend.team_canvas import apply_team


@pytest.mark.parametrize(
    ("name", "properties", "ids"),
    [
        ("Flashcard", {"front": "question", "back": "answer"}, ["question", "answer"]),
        (
            "Kanban",
            {
                "items": {"@path": "/user/items"},
                "groups": [{"id": "todo", "label": "План"}],
                "groupField": "stage",
                "cardTemplate": "entry",
            },
            ["entry"],
        ),
        ("SortableList", {"items": {"@path": "/user/items"}, "itemTemplate": "entry"}, ["entry"]),
    ],
)
def test_generated_component_templates_belong_to_canvas(name, properties, ids):
    payload = {
        "surfaceId": "example",
        "catalogId": get_catalog().catalog_id,
        "components": [
            {"id": "root", "component": name, **properties},
            *[{"id": key, "component": "Text", "text": key} for key in ids],
        ],
        "dataModel": {"user": {"items": [{"id": "a", "stage": "todo"}]}},
    }
    message = {"version": "1.0", "createSurface": payload}
    assert set(apply_team({}, [message])["components"]) == {"root", *ids}

    payload["components"].pop()
    with pytest.raises(Problem, match="invalid_ui"):
        apply_team({}, [message])
