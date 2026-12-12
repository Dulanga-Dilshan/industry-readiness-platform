import pytest

from classifier import classify
from classifier.legacy import classify as legacy
from classifier.phase01 import classify as phase01


@pytest.mark.parametrize(("description", "context"), [
    ("Experience with Docker is required.", "mandatory"),
    ("Docker experience would be an advantage.", "desirable"),
    ("No Docker experience required.", "negated"),
    ("Our team uses Docker.", "reference"),
    ("Docker may be involved.", "uncertain"),
])
def test_explicit_requirement_context(description, context):
    result = classify("", description)
    assert result.skills == ("Docker",)
    assert result.evidence[0].context == context
    if context == "negated":
        assert result.scores["devops_cloud"] == 0


def test_context_keeps_technical_terms_and_broader_evidence_separate():
    result = classify("Developer", "C++, C#, .NET, Node.js and CI/CD are required. Experience with React Native.")
    assert set(result.skills) == {"C++", "C#", ".NET", "Node.js", "CI/CD", "React Native"}
    git = classify("", "Git required. GitHub Copilot used.")
    item = next(item for item in git.evidence if item.skill.name == "Git")
    assert "version_control" in item.broader_skill_ids
    assert "Version Control" not in git.skills
    contrast = classify("", "Docker is required but no prior experience with Kubernetes is required.")
    assert {item.skill.name: item.context for item in contrast.evidence} == {"Docker": "mandatory", "Kubernetes": "negated"}


@pytest.mark.parametrize(("title", "primary", "secondary"), [
    ("DevSecOps Engineer", "devops_cloud", "cybersecurity"),
    ("MLOps Engineer", "data_ai", "devops_cloud"),
    ("Cloud Security Engineer", "cybersecurity", "devops_cloud"),
    ("Data Platform Engineer", "devops_cloud", "data_ai"),
    ("Site Reliability Engineer", "devops_cloud", ""),
])
def test_interdisciplinary_roles_have_explainable_evidence(title, primary, secondary):
    result = classify(title)
    assert (result.cluster, result.secondary_cluster) == (primary, secondary)
    assert result.relevance == "it" and result.rationale


def test_non_it_title_and_preserved_baselines():
    text = "SQL, Python and statistics for monthly reports."
    assert classify("Accountant", text).cluster == "other"
    assert classify("Accountant", text).relevance == "non_it"
    assert phase01("Accountant", text).cluster == "data_ai"
    assert legacy("", "Grafana").skills == ("Prometheus",)
    assert phase01("", "Grafana").skills == ("Grafana",)
    assert classify("", "Communication and teamwork").relevance == "uncertain"
