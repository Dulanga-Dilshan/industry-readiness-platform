import os
from pathlib import Path

import pytest
import yaml

from advisor.curriculum.tools import CurriculumTools
from advisor.curriculum.validator import load_curriculum, load_glossary
from advisor.tools.envelope import ToolResult

FX = os.path.join(os.path.dirname(__file__), "fixtures")
GLOSS = os.path.join(os.path.dirname(__file__), "..", "data", "skills_glossary.txt")


def tools(name="curriculum_ok.yaml"):
    return CurriculumTools(load_curriculum(os.path.join(FX, name), GLOSS))


def test_valid_file_loads():
    st = load_curriculum(os.path.join(FX, "curriculum_ok.yaml"), GLOSS)
    assert st.status == "ok" and len(st.curriculum.semesters) == 4


def test_bad_file_gives_readable_errors_with_lines_and_suggestions():
    st = load_curriculum(os.path.join(FX, "curriculum_bad.yaml"), GLOSS)
    assert st.status == "unavailable"
    text = "\n".join(str(i) for i in st.issues)
    assert "unknown skill 'Pyhton'. Did you mean 'Python'?" in text
    assert "unknown cluster 'Data and AI'. Did you mean 'Data & AI'?" in text
    assert "duplicate module code 'A-1'" in text
    assert "level 'expert'" in text and "semester id 'three'" in text and "has no modules" in text
    assert any(i.line for i in st.issues)                      # line numbers present for YAML


def test_missing_file_is_unavailable_not_fatal():
    st = load_curriculum("/nope/curriculum.yaml", GLOSS)
    assert st.status == "unavailable"
    r = CurriculumTools(st).get_curriculum_progress("3.1")
    assert r.status == "unavailable" and "not found" in r.reason


def test_template_warns_about_example_data(tmp_path):
    data = yaml.safe_load(Path(FX, "curriculum_ok.yaml").read_text(encoding="utf-8"))
    data["program"]["id"] = "EXAMPLE-PROGRAM"
    fixture = tmp_path / "example.yaml"
    fixture.write_text(yaml.safe_dump(data), encoding="utf-8")
    st = load_curriculum(str(fixture), GLOSS)
    assert st.status == "ok"
    assert any("template" in i.message for i in st.issues)


def test_json_is_accepted(tmp_path):
    import json, yaml
    data = yaml.safe_load(open(os.path.join(FX, "curriculum_ok.yaml")))
    p = tmp_path / "c.json"
    p.write_text(json.dumps(data))
    assert load_curriculum(str(p), GLOSS).status == "ok"


def test_completed_current_upcoming_rule():
    r = tools().get_curriculum_progress("3.1")
    d = r.data
    assert [m["code"] for m in d["completed"]] == ["T-101", "T-201"]
    assert [m["code"] for m in d["current"]] == ["T-301"]
    assert [m["code"] for m in d["upcoming"]] == ["T-401"] and d["upcoming"][0]["semester"] == "4.1"
    assert set(d["skills_covered"]) == {"Python", "SQL", "JavaScript", "HTML"}


def test_semester_missing_or_unknown_is_error_with_ask():
    t = tools()
    assert t.get_curriculum_progress(None).status == "error"
    r = t.get_curriculum_progress("9.9")
    assert r.status == "error" and "ask the student" in r.reason


async def top(items, status="ok", as_of="2026-11-13T00:00:00Z"):
    async def fn(cluster, window, limit):
        if status == "ok":
            return ToolResult.ok({"items": items}, as_of)
        return ToolResult(status=status, reason="down")
    return fn


async def test_gaps_with_demand_data():
    items = [{"skill": "Python", "count": 120}, {"skill": "Docker", "count": 90}, {"skill": "Kubernetes", "count": 70},
             {"skill": "SQL", "count": 60}]
    r = await tools().get_skill_gaps("3.1", "Software Engineering", await top(items))
    d = r.data
    assert d["demand_status"] == "ok" and d["as_of"].startswith("2026-11-13")
    assert [c["skill"] for c in d["covered"]] == ["Python", "SQL"]
    gaps = {g["skill"]: g for g in d["gaps"]}
    assert gaps["Docker"]["coming_in"] == "4.1"            # later semester
    assert gaps["Kubernetes"]["coming_in"] is None
    assert d["not_in_curriculum"] == ["Kubernetes"]


async def test_gaps_without_demand_data_still_returns_curriculum_part():
    for status in ("unavailable", "error", "empty"):
        r = await tools().get_skill_gaps("3.1", "Software Engineering", await top([], status))
        assert r.status == "ok"
        assert r.data["demand_status"] in ("unavailable", "empty")
        assert "Python" in r.data["skills_covered"] and r.data["gaps"] == []


async def test_gaps_skill_matching_is_case_insensitive():
    r = await tools().get_skill_gaps("3.1", "x", await top([{"skill": "python", "count": 5}]))
    assert r.data["covered"][0]["modules"] == ["T-101"]


async def test_university_curriculum_progress_and_skill_gaps_for_all_semesters():
    curriculum = Path(__file__).resolve().parents[1] / "curriculum" / "curriculum.yaml"
    state = load_curriculum(str(curriculum), GLOSS)
    assert state.status == "ok" and not state.issues
    assert state.curriculum.competency_mapping_status == "provisional"
    ct = CurriculumTools(state)
    assert [(s.id, len(s.modules)) for s in state.curriculum.semesters] == [
        ("1.1", 6), ("1.2", 7), ("2.1", 6), ("2.2", 7), ("3.1", 7), ("3.2", 8), ("4.1", 2), ("4.2", 7)
    ]
    assert sum(m.credits for s in state.curriculum.semesters for m in s.modules) == 135
    assert len({label.casefold() for s in state.curriculum.semesters for m in s.modules for label in m.handbook_skills}) == 126
    assert sum(bool(m.handbook_skills) for s in state.curriculum.semesters for m in s.modules) == 28
    for semester in state.curriculum.semesters:
        result = ct.get_curriculum_progress(semester.id)
        assert result.status == "ok"
        assert {m["code"] for m in result.data["current"]} == {m.code for m in semester.modules}
        assert sum(len(result.data[key]) for key in ("current", "completed", "upcoming")) == 50
        assert result.data["program"]["competency_mapping_status"] == "provisional"
        gaps = await ct.get_skill_gaps(semester.id, "Networking & Infrastructure", await top(
            [{"skill": "VLAN", "count": 10}, {"skill": "ETL", "count": 5}]))
        assert gaps.status == "ok" and gaps.data["not_in_curriculum"] == ["ETL"]
        if semester.id < "3.2":
            assert next(g for g in gaps.data["gaps"] if g["skill"] == "VLAN")["coming_in"] == "3.2"
        else:
            assert next(g for g in gaps.data["covered"] if g["skill"] == "VLAN")["modules"] == ["TICT3214"]
    modules = {semester.id: {m.code: m.name for m in semester.modules} for semester in state.curriculum.semesters}
    assert modules["1.2"]["TICT1212"] == "Discrete Structures"
    assert modules["2.1"]["TICT2113"] == "Data Structures and Algorithms"


def test_provisional_curriculum_cannot_claim_coverage_from_an_unmatched_label(tmp_path):
    data = yaml.safe_load(Path(FX, "curriculum_ok.yaml").read_text(encoding="utf-8"))
    data["competency_mapping_status"] = "provisional"
    for semester in data["semesters"]:
        for module in semester["modules"]:
            module["handbook_skills"] = list(module.get("skills", ()))
    module = data["semesters"][0]["modules"][0]
    module["handbook_skills"] = ["Programming"]
    module["skills"] = ["Python"]
    fixture = tmp_path / "curriculum.yaml"
    fixture.write_text(yaml.safe_dump(data), encoding="utf-8")
    state = load_curriculum(str(fixture), GLOSS)
    assert state.status == "unavailable"
    assert any("skills must match the canonical handbook mapping" in issue.message for issue in state.issues)


def test_new_taxonomy_vocabulary_does_not_expand_reviewed_curriculum(tmp_path):
    data = yaml.safe_load(Path(FX, "curriculum_ok.yaml").read_text(encoding="utf-8"))
    module = data["semesters"][0]["modules"][0]
    module["handbook_skills"] = ["Python", "Grafana"]
    fixture = tmp_path / "curriculum.yaml"
    fixture.write_text(yaml.safe_dump(data), encoding="utf-8")
    state = load_curriculum(str(fixture), GLOSS)
    assert state.status == "ok"
    assert state.curriculum.semesters[0].modules[0].skills == ["Python"]
