"""Build and load generated taxonomy artifacts in isolated Python and Node containers."""

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from export_taxonomy import PACKAGES, ROOT, SCRAPER, SOURCE, Taxonomy, read_payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python-image", default="python:3.12-slim")
    parser.add_argument("--node-image", default="node:22-alpine")
    args = parser.parse_args()
    taxonomy = Taxonomy(read_payload(SOURCE / "skills.json"))
    expected = taxonomy.fingerprint
    # Use Scraper's real context and ignore file. Only the classifier is copied.
    scraper_test = f"""ARG PYTHON_IMAGE=python:3.12-slim
FROM ${{PYTHON_IMAGE}}
WORKDIR /check
COPY src/classifier ./classifier
RUN python -c 'from classifier.taxonomy import active; from pathlib import Path; t = active(); assert t.version == "{taxonomy.version}"; assert t.fingerprint == "{expected}"; assert Path("classifier/taxonomy/skills.schema.json").is_file(); assert Path("classifier/legacy/manifest.json").is_file()'
"""
    subprocess.run([
        "docker", "build", "--network=none", "--progress=plain", "-f", "-",
        "--build-arg", f"PYTHON_IMAGE={args.python_image}", str(SCRAPER),
    ], input=scraper_test, text=True, check=True)

    with tempfile.TemporaryDirectory(prefix="irp-taxonomy-") as directory:
        context = Path(directory).resolve()
        if context.parent != Path(tempfile.gettempdir()).resolve():
            raise ValueError("unexpected Docker smoke context directory")
        for i, package in enumerate(PACKAGES):
            target = context / str(i) / "irp_taxonomy"
            target.mkdir(parents=True)
            for file in ("__init__.py", "runtime.py", "skills.json"):
                shutil.copyfile(package / file, target / file)
        shutil.copyfile(ROOT / "frontend/src/lib/skill-taxonomy.generated.json", context / "frontend.json")
        package_ids = range(len(PACKAGES))
        copy_packages = "\n".join(f"COPY {i} /check/{i}" for i in package_ids)
        services = " ".join(map(str, package_ids))
        (context / "Dockerfile").write_text(
            f"""ARG PYTHON_IMAGE=python:3.12-slim
ARG NODE_IMAGE=node:22-alpine
FROM ${{PYTHON_IMAGE}} AS python_check
WORKDIR /check
{copy_packages}
RUN for service in {services}; do PYTHONPATH=/check/$service python -c 'from irp_taxonomy import active; t = active(); assert t.version == "{taxonomy.version}"; assert t.fingerprint == "{expected}"; assert t.resolve("Postgres").id == "postgresql"' || exit 1; done
FROM ${{NODE_IMAGE}}
WORKDIR /check
COPY --from=python_check /check/0/irp_taxonomy/skills.json ./python-skills.json
COPY frontend.json ./
RUN node -e 'const tax = require("./frontend.json"); if (tax.version !== "{taxonomy.version}" || tax.fingerprint !== "{expected}" || tax.ids_by_label["postgres"] !== "postgresql") process.exit(1)'
""",
            encoding="utf-8",
        )
        subprocess.run([
            "docker", "build", "--network=none", "--progress=plain",
            "--build-arg", f"PYTHON_IMAGE={args.python_image}", "--build-arg", f"NODE_IMAGE={args.node_image}",
            str(context),
        ], check=True)
    print(json.dumps({"status": "passed", "taxonomy_fingerprint": expected}))


if __name__ == "__main__":
    main()
