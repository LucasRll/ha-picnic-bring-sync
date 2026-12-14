import json
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "picnic_bring_sync" / "app"))
sys.path.insert(0, str(ROOT / "tests"))

from http.server import ThreadingHTTPServer  # noqa: E402

from ha import HomeAssistant  # noqa: E402
from main import App, make_handler  # noqa: E402
from mock_ha import BRING, PICNIC, FakeHA, make_server  # noqa: E402
from quantity import parse_quantity  # noqa: E402
from store import Store  # noqa: E402
from sync import wait_for  # noqa: E402


@pytest.mark.parametrize(
    "text,expected",
    [
        ("", 1), (None, 1), ("2", 2), ("2x", 2), ("2 x", 2), ("x3", 3), ("× 4", 4),
        ("3 Stück", 3), ("2 Dosen", 2), ("4 Pck.", 4), ("500 g", 1), ("1,5 l", 1),
        ("bio", 1), ("0", 1), ("99", 10), ("2 Flaschen", 2),
    ],
)
def test_parse_quantity(text, expected):
    assert parse_quantity(text, 10) == expected


@pytest.fixture
def env(tmp_path):
    fake = FakeHA()
    ha_server = make_server(fake)
    threading.Thread(target=ha_server.serve_forever, daemon=True).start()
    ha = HomeAssistant(f"http://127.0.0.1:{ha_server.server_port}/api", "token")
    options = {
        "bring_entity": BRING, "picnic_entity": PICNIC, "max_quantity": 10,
        "notification": True, "notify_service": "notify.mobile_app_test",
    }
    app = App(ha, Store(tmp_path), options)
    app_server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app, True))
    threading.Thread(target=app_server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{app_server.server_port}"

    def call(method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read())

    call.base = base
    yield fake, app, call
    ha_server.shutdown()
    app_server.shutdown()


def test_items_quantities_and_mapping(env):
    fake, app, call = env
    status, data = call("GET", "/api/items")
    assert status == 200
    by_name = {i["summary"]: i for i in data["items"]}
    assert by_name["Hafermilch"]["quantity"] == 3
    assert by_name["Kokosmilch"]["quantity"] == 2
    assert by_name["Kürbiskerne"]["quantity"] == 1
    assert by_name["Aufschnitt"]["search"] == "Aufschnitt"

    call("POST", "/api/mappings", {"bring": "Aufschnitt", "search": "veganer Aufschnitt"})
    _, data = call("GET", "/api/items")
    item = next(i for i in data["items"] if i["summary"] == "Aufschnitt")
    assert item["search"] == "veganer Aufschnitt" and item["mapped"]

    # gleicher Begriff wie Bring-Name -> Zuordnung entfällt
    call("POST", "/api/mappings", {"bring": "aufschnitt", "search": "Aufschnitt"})
    _, data = call("GET", "/api/mappings")
    assert data["mappings"] == []


def test_sync_flow(env):
    fake, app, call = env
    _, data = call("GET", "/api/items")
    items = {i["summary"]: i for i in data["items"]}
    selected = [items[n] for n in ("Hafermilch", "Heiße Zitrone", "Aufschnitt", "Tomatenmark")]
    selected[2] = {**selected[2], "search": "veganer Aufschnitt"}

    status, _ = call("POST", "/api/sync", {"items": selected})
    assert status == 202
    result = wait_for(app.sync)

    by_name = {r["summary"]: r for r in result["results"]}
    assert by_name["Hafermilch"]["status"] == "done" and by_name["Hafermilch"]["added"] == 3
    assert by_name["Heiße Zitrone"]["status"] == "not_found"
    assert by_name["Aufschnitt"]["status"] == "done"
    assert result["summary"]["done"] == 3 and result["summary"]["not_found"] == 1

    assert fake.cart.count("Hafermilch") == 3
    assert "veganer Aufschnitt" in fake.cart

    open_names = {i["summary"] for i in fake.bring if i["status"] == "needs_action"}
    assert "Heiße Zitrone" in open_names  # nicht gefunden -> bleibt
    assert "Getränke" in open_names  # nicht ausgewählt -> bleibt
    assert not {"Hafermilch", "Aufschnitt", "Tomatenmark"} & open_names  # abgehakt
    assert any(i["summary"] == "Hafermilch" and i["status"] == "completed" for i in fake.bring)

    services = [n["service"] for n in fake.notifications]
    assert services == ["persistent_notification.create", "notify.mobile_app_test"]
    assert "Heiße Zitrone" in fake.notifications[0]["message"]

    _, hist = call("GET", "/api/history")
    assert hist["history"][0]["summary"]["done"] == 3


def test_bad_config_lists_todo_entities(env):
    fake, app, call = env
    app.options["bring_entity"] = "todo.bring"
    _, data = call("GET", "/api/items")
    assert "todo.bring" in data["error"]
    assert [l["entity_id"] for l in data["todo_lists"]] == [PICNIC, "todo.putzplan", BRING]


def test_empty_selection_rejected(env):
    _, _, call = env
    status, data = call("POST", "/api/sync", {"items": []})
    assert status == 400 and "Keine Artikel" in data["error"]


def test_static_and_traversal(env):
    _, _, call = env
    base = call.base
    with urllib.request.urlopen(base + "/") as resp:
        assert b"Picnic Sync" in resp.read()
    with urllib.request.urlopen(base + "/app.js") as resp:
        assert "javascript" in resp.headers["Content-Type"]
    with urllib.request.urlopen(base + "/../../main.py") as resp:
        assert b"Picnic Sync" in resp.read()  # fällt auf index.html zurück


def test_picnic_unavailable_blocks_sync_and_reload(env):
    fake, app, call = env
    fake.picnic_unavailable = True
    _, data = call("GET", "/api/items")
    assert data["picnic_available"] is False
    assert len(data["items"]) == 12  # Liste wird trotzdem angezeigt
    status, err = call("POST", "/api/sync", {"items": data["items"][:1]})
    assert status == 409 and "nicht verfügbar" in err["error"]
    assert fake.cart == []

    _, res = call("POST", "/api/picnic/reload", {})
    assert res["picnic_available"] is True
    assert ("homeassistant.reload_config_entry", {"entity_id": PICNIC}) in fake.calls
