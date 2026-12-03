"""The 3D models list (web/models/models.json) and scripts/shrink_model.py, which adds a model to it."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("shrink_model", ROOT / "scripts" / "shrink_model.py")
shrink = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shrink)
TEXT = (ROOT / "web" / "models" / "models.json").read_text(encoding="utf-8")


def test_the_list_is_written_back_exactly_as_it_is_stored():
    """One model per line: adding a model is a one-line change in the diff, and rewriting changes nothing else."""
    assert shrink.dump_manifest(json.loads(TEXT)) == TEXT


def test_a_new_model_is_added_and_an_existing_one_updated_in_place():
    m = json.loads(TEXT)
    out = shrink.add_to_manifest(m, "figure", "mentor", {"height": 1.2})
    assert list(out["figures"])[-1] == "mentor" and out["figures"]["mentor"] == {"height": 1.2}
    out = shrink.add_to_manifest(out, "figure", "orc", {"height": 1.1})
    assert out["figures"]["orc"] == {"height": 1.1} and list(out["figures"]).index("orc") == list(m["figures"]).index("orc")
    out = shrink.add_to_manifest(out, "furniture", "barrel", {"height": .6, "shrink": True})
    assert out["furniture"]["barrel"] == {"height": .6, "shrink": True}
    out = shrink.add_to_manifest(out, "board", "torch")
    assert out["board"] == m["board"]                                    # already listed: once only
    out = shrink.add_to_manifest(out, "board", "banner")
    assert out["board"][-1] == "banner"
    assert m == json.loads(TEXT)                                          # the input is not changed
    assert '    "mentor": {"height": 1.2}\n' in shrink.dump_manifest(out)
    out = shrink.add_to_manifest(out, "decor", "barrel", {"height": .4})
    assert out["decor"]["barrel"] == {"height": .4} and out["furniture"]["barrel"] == {"height": .6, "shrink": True}
    assert json.loads(shrink.dump_manifest(out)) == out


def test_a_list_without_room_dressing_gets_its_section_when_the_first_is_added():
    m = {k: v for k, v in json.loads(TEXT).items() if k != "decor"}
    assert '"decor"' not in shrink.dump_manifest(m)
    out = shrink.add_to_manifest(m, "decor", "banner", {"height": .75, "wall": True})
    assert '    "banner": {"height": 0.75, "wall": true}\n' in shrink.dump_manifest(out)


def test_where_each_kind_of_model_goes():
    assert shrink.target_path("figure", "orc") == ROOT / "web" / "models" / "orc.glb"
    assert shrink.target_path("furniture", "chest") == ROOT / "web" / "models" / "furniture" / "chest.glb"
    assert shrink.target_path("board", "door") == ROOT / "web" / "models" / "board" / "door.glb"
    assert shrink.target_path("decor", "chains") == ROOT / "web" / "models" / "decor" / "chains.glb"
