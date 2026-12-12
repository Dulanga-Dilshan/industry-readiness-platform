import pytest

from classifier import CLUSTERS, OTHER, classify, classify_many
from classifier.legacy import classify as classify_legacy
from classifier.taxonomy import active

CASES = [
    ("DevOps Engineer Intern", "Docker, Kubernetes, CI/CD pipelines on AWS", "devops_cloud"),
    ("QA Intern", "Write test cases, Selenium, Postman", "software_engineering"),
    ("SOC Analyst", "Monitor SIEM alerts, incident response", "cybersecurity"),
    ("Network Engineer", "CCNA, routing and switching, firewall", "networking_infrastructure"),
    ("Data Scientist Intern", "Python, pandas, machine learning, Power BI", "data_ai"),
    ("Backend Developer", "Java, Spring Boot, MySQL, REST APIs", "software_engineering"),
    ("Graphic Designer", "Photoshop and Illustrator", OTHER),
    ("HR Intern", "recruitment and MS Office", OTHER),
]


@pytest.mark.parametrize("title,description,expected", CASES)
def test_cluster(title, description, expected):
    assert classify(title, description).cluster == expected


def test_title_alone_is_enough():
    r = classify("Software Engineer Intern", "")
    assert r.cluster == "software_engineering" and r.confidence > 0.5


def test_skills_are_whole_words():
    skills = classify("Dev", "We use JavaScript, MySQL and C++ and C#.").skills
    assert "JavaScript" in skills and "MySQL" in skills and "C++" in skills and "C#" in skills
    assert "Java" not in skills and "SQL" not in skills      # not inside javascript / mysql


def test_empty_input_is_other():
    assert classify(None, None).cluster == OTHER
    assert classify("", "").confidence == 0.0


def test_classify_many_keeps_order():
    out = classify_many([(t, d) for t, d, _ in CASES])
    assert [r.cluster for r in out] == [c for _, _, c in CASES]
    assert all(r.cluster in CLUSTERS or r.cluster == OTHER for r in out)


@pytest.mark.parametrize(("text", "explicit", "legacy"), [
    ("Grafana", "Grafana", "Prometheus"), ("Burp Suite", "Burp Suite", "Metasploit"),
    ("NIST frameworks", "NIST Frameworks", "ISO 27001"), ("dbt", "dbt", "Airflow"),
    ("Juniper", "Juniper", "MikroTik"), ("CCNP", "CCNP", "CCNA"),
    ("React Native", "React Native", "React"), ("GitHub Copilot", "GitHub Copilot", "Git"),
])
def test_related_tools_are_distinct_from_legacy_aliases(text, explicit, legacy):
    assert classify("", text).skills == (explicit,)
    assert legacy in classify_legacy("", text).skills


def test_matching_handles_overlaps_short_names_unicode_and_duplicates():
    text = "We go to work and react to feedback. 100 ml. C and R are letters. JavaScript, JavaScript, Ｐｙｔｈｏｎ."
    assert classify("", text).skills == ("JavaScript", "Python")
    text = "C programming, R language, and Go developer roles use React Native and React.js. GitHub Copilot; Git. AI and ML."
    assert classify("", text).skills == (
        "Artificial Intelligence", "C", "Git", "GitHub Copilot", "Go", "Machine Learning", "R", "React", "React Native",
    )
    assert classify("", "Skills: C. Experience with Go. Proficient in R.").skills == ("C", "Go", "R")


def test_professional_competencies_do_not_classify_an_unrelated_role():
    result = classify("Office Coordinator", "Communication, teamwork, problem-solving, Scrum and project management.")
    assert result.cluster == OTHER
    assert result.skills == ("Communication", "Problem-solving", "Project Management", "Scrum", "Teamwork")
    assert not any(result.scores.values())


def test_equivalent_aliases_share_a_single_mention():
    result = classify("", "Amazon Web Services, AWS, PostgreSQL, Postgres, K8s, Kubernetes, CI/CD.")
    assert result.skills == ("AWS", "CI/CD", "Kubernetes", "PostgreSQL")


def test_classifier_uses_scraper_owned_taxonomy():
    taxonomy = active()
    assert taxonomy.version == "1.0.0"
    assert taxonomy.resolve("Postgres").id == "postgresql"
    assert classify("", "Postgres").skills == ("PostgreSQL",)
