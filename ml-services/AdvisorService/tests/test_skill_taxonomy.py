from advisor.cv_comparison import compare_skill_coverage


def test_cv_fallback_uses_exact_aliases_and_keeps_related_skills_distinct():
    result = compare_skill_coverage(
        "", ["Grafana", "React", "Git", "Postgres", "Cybersecurity"],
        "Used Prometheus, React Native, GitHub Copilot, PostgreSQL and Burp Suite.", [],
    )
    assert result.overall_score == 20
    assert result.missing == ["Grafana", "React", "Git", "Cybersecurity"]


def test_cv_discovers_explicit_skills_and_keeps_legacy_compound_label():
    discovered = compare_skill_coverage("Track incidents in Grafana and ship using K8s.", [], "Managed Kubernetes.", [])
    assert discovered.overall_score == 50 and discovered.missing == ["Grafana"]
    compound = compare_skill_coverage("", ["HTML/CSS"], "Built pages with HTML and CSS.", [])
    assert compound.overall_score == 100 and not compound.missing
