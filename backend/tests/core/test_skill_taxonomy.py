import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from irp_taxonomy import Taxonomy, active, load_bundle, read_payload

ROOT = Path(__file__).resolve().parents[3]
SCRAPER = ROOT / "ml-services/Scraper"
SOURCE = SCRAPER / "src/classifier/taxonomy"


def test_source_schema_and_generated_consumers_agree(tmp_path):
    payload = read_payload(SOURCE / "skills.json")
    schema = json.loads((SOURCE / "skills.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(payload)
    assert Taxonomy(payload).version == active().version == "1.0.0"
    assert Taxonomy(dict(reversed(list(payload.items())))).fingerprint == active().fingerprint
    assert len(active().fingerprint) == 64
    subprocess.run([sys.executable, str(SCRAPER / "scripts/export_taxonomy.py"), "--check"], check=True, cwd=tmp_path)


@pytest.mark.parametrize("field", ["version", "fingerprint"])
def test_generated_bundle_rejects_mismatched_release_metadata(tmp_path, field):
    payload = read_payload(SOURCE / "skills.json")
    bundle = {"version": active().version, "fingerprint": active().fingerprint, "taxonomy": payload}
    bundle[field] = "incorrect"
    path = tmp_path / "skills.json"
    path.write_text(json.dumps(bundle), encoding="utf-8")
    with pytest.raises(ValueError, match="version or fingerprint mismatch"):
        load_bundle(path)


@pytest.mark.parametrize(("invalid", "message"), [
    ({"id": "java"}, "duplicate skill ID"),
    ({"aliases": ["  ＪＡＶＡ "]}, "alias collision"),
    ({"relationships": [{"type": "related", "target": "missing"}]}, "invalid relationship"),
    ({"relationships": [{"type": "broader", "target": "python"}]}, "invalid relationship"),
    ({"weights": {"other": 1}}, "invalid career-cluster weight"),
    ({"weights": {"software_engineering": True}}, "invalid career-cluster weight"),
    ({"deprecated": True, "replacement": "missing"}, "invalid replacement"),
])
def test_rejects_invalid_taxonomy(invalid, message):
    payload = copy.deepcopy(read_payload(SOURCE / "skills.json"))
    payload["skills"][0].update(invalid)
    with pytest.raises(ValueError, match=message):
        Taxonomy(payload)


def test_rejects_cyclic_competencies():
    payload = read_payload(SOURCE / "skills.json")
    for skill, other in zip(payload["skills"][:2], ["java", "python"], strict=True):
        skill["relationships"] = [{"type": "broader", "target": other}]
    with pytest.raises(ValueError, match="cyclic"):
        Taxonomy(payload)
