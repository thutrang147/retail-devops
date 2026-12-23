"""Kiểm tra tính nhất quán giữa bundle, workflows, scripts và policy - bắt lỗi cấu hình trước khi deploy."""
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github" / "workflows"


def load(p):
    return yaml.safe_load((ROOT / p).read_text(encoding="utf-8"))


def all_workflows():
    return {p.name: yaml.safe_load(p.read_text(encoding="utf-8")) for p in WF.glob("*.yml")}


def test_bundle_targets_and_schemas():
    b = load("databricks.yml")
    assert set(b["targets"]) == {"dev", "staging", "prod"}
    assert b["targets"]["dev"]["mode"] == "development"
    for t in ("staging", "prod"):
        assert b["targets"][t]["mode"] == "production"
        assert "root_path" in b["targets"][t]["workspace"]  # bắt buộc khi deploy production bằng user
    schemas = {t: b["targets"][t]["variables"]["schema"] for t in b["targets"]}
    assert schemas == {"dev": "retail_dev", "staging": "retail_stg", "prod": "retail_prod"}
    export = (ROOT / "scripts/export_gold_to_s3.py").read_text(encoding="utf-8")
    assert '"staging": "retail_stg"' in export and '"prod": "retail_prod"' in export


def test_bundle_resource_references_exist():
    b = load("databricks.yml")
    res = {}
    for f in (ROOT / "resources").glob("*.yml"):
        for kind, items in yaml.safe_load(f.read_text(encoding="utf-8"))["resources"].items():
            res.setdefault(kind, set()).update(items)
    text = "\n".join(f.read_text(encoding="utf-8") for f in (ROOT / "resources").glob("*.yml"))
    for kind, name in re.findall(r"\$\{resources\.(\w+)\.(\w+)\.", text):
        assert name in res.get(kind, set()), f"missing resource {kind}.{name}"
    for var in re.findall(r"\$\{var\.(\w+)\}", text):
        assert var in b["variables"], f"missing variable {var}"
    for path in re.findall(r"path: \.\./(src/[\w/]+\.py)", text):
        assert (ROOT / path).exists(), path


def test_landing_path_matches_scripts():
    pipe = (ROOT / "resources/orders_pipeline.yml").read_text(encoding="utf-8")
    assert "/retail_landing/orders_raw/${bundle.target}/" in pipe
    for s in ("sync_s3_to_volume.py",):
        assert "/Volumes/workspace/retail_landing/orders_raw" in (ROOT / "scripts" / s).read_text(encoding="utf-8")
    sql = (ROOT / "scripts/setup_landing.sql").read_text(encoding="utf-8")
    assert "workspace.retail_landing.orders_raw" in sql


def test_workflows_use_only_documented_variables():
    documented = {"AWS_REGION", "AWS_DEPLOY_ROLE_ARN", "DATABRICKS_SECRET_NAME", "DATABRICKS_HOST",
                  "LANDING_BUCKET", "ARTIFACTS_BUCKET", "SERVING_BUCKET"}
    guide = (ROOT / "HUONG_DAN_TRIEN_KHAI.md").read_text(encoding="utf-8")
    used = set()
    for p in WF.glob("*.yml"):
        used |= set(re.findall(r"vars\.(\w+)", p.read_text(encoding="utf-8")))
    assert used <= documented, used - documented
    for v in documented:
        assert f"`{v}`" in guide
    for path in WF.glob("*.yml"):
        text = path.read_text(encoding="utf-8")
        allowed = {
            "databricks-validate.yml": ("bundle-validate", "staging"),
            "cd.yml": ("staging", "staging"),
            "reset-staging.yml": ("reset", "staging"),
            "deploy-prod.yml": ("prod", "prod"),
            "run-prod.yml": ("run", "prod"),
        }
        if path.name in allowed:
            job_id, env = allowed[path.name]
            job = yaml.safe_load(text)["jobs"][job_id]
            assert job["environment"] == env
            token = "${{ secrets.DATABRICKS_TOKEN }}"
            assert any(s.get("env", {}).get("DATABRICKS_TOKEN") == token for s in job["steps"])
            assert text.count(token) == 1
            text = text.replace(token, "")
        assert "secrets." not in text, path.name


def test_jobs_needing_aws_have_oidc_and_environment():
    for name, wf in all_workflows().items():
        perms = wf.get("permissions", {})
        for job_name, job in wf["jobs"].items():
            text = json.dumps(job)
            if "setup-env" in text or "configure-aws-credentials" in text:
                assert job.get("permissions", perms).get("id-token") == "write", name
                assert job.get("environment"), f"{name}:{job_name} cần environment để khớp OIDC sub"


def test_databricks_workflows_share_concurrency_group():
    for name in ("cd.yml", "release.yml", "run-prod.yml", "rollback.yml", "reset-staging.yml"):
        wf = all_workflows()[name]
        assert wf["concurrency"]["group"] == "databricks-free-edition", name


def test_ci_matrix_build_dependency_and_bundle_validation():
    workflows = all_workflows()
    jobs = workflows["ci.yml"]["jobs"]
    test = jobs["test"]
    assert test["name"] == "test (Python ${{ matrix.python-version }})"
    assert set(test["strategy"]["matrix"]["python-version"]) == {"3.11", "3.12", "3.13"}
    assert jobs["build"]["name"] == "build"
    assert jobs["build"]["needs"] == "test"
    validate = workflows["databricks-validate.yml"]["jobs"]["bundle-validate"]
    assert validate["environment"] == "staging"
    assert any("databricks bundle validate" in step.get("run", "") for step in validate["steps"])


def test_composite_action_inputs_provided():
    action = load(".github/actions/setup-env/action.yml")
    required = {k for k, v in action["inputs"].items() if v.get("required")}
    for name, wf in all_workflows().items():
        for job in wf["jobs"].values():
            if "uses" in job:
                assert job["uses"] == "./.github/workflows/deploy-prod.yml"
                assert job.get("secrets") == "inherit", f"{name}: DATABRICKS_TOKEN sẽ rỗng nếu thiếu secrets: inherit"
                inputs = load(job["uses"])[True]["workflow_call"]["inputs"]
                assert {k for k, v in inputs.items() if v.get("required")} <= job["with"].keys()
                continue
            for step in job["steps"]:
                if step.get("uses") == "./.github/actions/setup-env":
                    assert required <= set(step.get("with", {})), name


def test_policy_templates_valid_and_consistent():
    trust = json.loads((ROOT / "aws/policies/trust-policy.template.json").read_text(encoding="utf-8"))
    subs = trust["Statement"][0]["Condition"]["StringEquals"]["token.actions.githubusercontent.com:sub"]
    assert {s.rsplit(":", 1)[1] for s in subs} == {"staging", "prod"}
    perms = (ROOT / "aws/policies/permissions-policy.template.json").read_text(encoding="utf-8")
    json.loads(perms)
    for b in ("landing", "artifacts", "serving"):
        assert f"<ACCOUNT_ID>-retail-devops-{b}" in perms
    assert "secret:retail-devops/databricks-*" in perms
