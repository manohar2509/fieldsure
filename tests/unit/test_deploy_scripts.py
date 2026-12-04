"""The deploy scripts in infra/gcp, tested without touching any cloud resource.

gcloud is replaced by a stub that records its arguments, and the shell helpers are cut out of the
real scripts and run in bash, so these tests exercise the actual code.
"""
import json
import os
import re
import runpy
import shutil
import subprocess
from pathlib import Path

import pytest

GCP = Path("infra/gcp")
DEPLOY = (GCP / "deploy.sh").read_text()


def bash(script: str, env: dict | None = None, cwd: Path | None = None):
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, cwd=cwd,
                          env={**os.environ, **(env or {})}, check=False)


@pytest.mark.parametrize("script", sorted(GCP.glob("*.sh")), ids=str)
def test_every_script_is_valid_bash(script):
    assert bash(f'bash -n "{script}"').returncode == 0


def test_the_outside_probe_does_not_use_the_path_cloud_run_reserves():
    # Google's front end answers /healthz itself, so a probe there fails even when the app is up.
    code = [ln for ln in DEPLOY.splitlines() if not ln.lstrip().startswith("#")]
    assert not [ln for ln in code if "healthz" in ln]
    assert any("curl" in ln and "/v1/auth/config" in ln for ln in code)


# ---- write_env_file -----------------------------------------------------------

def test_env_file_keeps_commas_equals_and_empty_values(tmp_path):
    helper = re.search(r"write_env_file\(\) \{.*?\n\}\n", DEPLOY, re.S).group(0)
    out = tmp_path / "env.json"
    result = bash(f'{helper}\nwrite_env_file "{out}" "A=1" "EMAILS=a@x.com,b@y.com" '
                  '"BINDINGS={\\"k\\":\\"v,w\\"}" "EMPTY=" "URL=https://h/p?q=1=2"')
    assert result.returncode == 0, result.stderr
    values = json.loads(out.read_text())
    assert values["EMAILS"] == "a@x.com,b@y.com" and values["EMPTY"] == ""
    assert values["URL"] == "https://h/p?q=1=2"
    assert json.loads(values["BINDINGS"]) == {"k": "v,w"}


# ---- demo login rule ----------------------------------------------------------

DEMO_RULE = re.search(r"# Demo login lets anyone.*?\nfi\n", DEPLOY, re.S).group(0)


def demo_login(environment: str, setting: str | None):
    """Run the real rule block for `environment`, with DEMO_LOGIN_ENABLED set or unset."""
    prepare = "unset DEMO_LOGIN_ENABLED" if setting is None else f"export DEMO_LOGIN_ENABLED={setting}"
    return bash(f'set -e\n{prepare}\nset -- {environment} tag\n{DEMO_RULE}\necho "$demo_login"')


def test_demo_login_defaults_on_in_staging_and_off_in_prod():
    assert demo_login("staging", None).stdout.strip() == "true"
    assert demo_login("prod", None).stdout.strip() == "false"


def test_staging_can_turn_demo_login_off():
    assert demo_login("staging", "false").stdout.strip() == "false"


@pytest.mark.parametrize("setting", ["true", "1", "yes"])
def test_prod_refuses_demo_login(setting):
    result = demo_login("prod", setting)
    assert result.returncode == 1
    assert "must be false in prod" in result.stderr


# ---- submit.sh with a stub gcloud ---------------------------------------------

@pytest.fixture()
def sandbox(tmp_path):
    """A copy of infra/gcp, a fake gcloud that records its arguments, and an optional .env."""
    shutil.copytree(GCP, tmp_path / "infra" / "gcp")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "gcloud"
    stub.write_text(f'#!/usr/bin/env bash\nprintf "%s\\n" "$@" > "{tmp_path}/args.txt"\n')
    stub.chmod(0o755)
    return tmp_path


def submit(sandbox, *args, env=None):
    clean = {k: v for k, v in os.environ.items()
             if k not in ("GOOGLE_OAUTH_CLIENT_ID", "BOOTSTRAP_OPS_EMAILS", "APP_PUBLIC_URL")
             and not k.startswith("SMTP_")}
    clean["PATH"] = f"{sandbox / 'bin'}:{clean['PATH']}"
    result = subprocess.run([str(sandbox / "infra/gcp/submit.sh"), *args], capture_output=True,
                            text=True, env={**clean, **(env or {})}, check=False)
    recorded = sandbox / "args.txt"
    return result, recorded.read_text().split("\n") if recorded.exists() else []


def test_staging_submit_passes_the_auth_settings_with_a_safe_separator(sandbox):
    result, args = submit(sandbox, "staging", env={
        "GOOGLE_OAUTH_CLIENT_ID": "client-1", "BOOTSTRAP_OPS_EMAILS": "a@x.com,b@y.com"})
    assert result.returncode == 0, result.stderr
    assert args[:3] == ["builds", "submit", "--project"]
    assert "infra/gcp/cloudbuild.yaml" in args
    assert "^|^_GOOGLE_OAUTH_CLIENT_ID=client-1|_BOOTSTRAP_OPS_EMAILS=a@x.com,b@y.com" in args


def test_settings_fall_back_to_the_local_env_file(sandbox):
    (sandbox / ".env").write_text(
        'JWT_SIGNING_KEY=never-passed\nGOOGLE_OAUTH_CLIENT_ID="from-file"\n'
        'BOOTSTRAP_OPS_EMAILS=owner@x.com\n')
    result, args = submit(sandbox, "staging")
    assert result.returncode == 0, result.stderr
    assert "^|^_GOOGLE_OAUTH_CLIENT_ID=from-file|_BOOTSTRAP_OPS_EMAILS=owner@x.com" in args
    assert not any("never-passed" in a for a in args)  # only the two settings are read


def test_a_missing_env_file_gives_empty_settings_not_an_error(sandbox):
    result, args = submit(sandbox, "staging")
    assert result.returncode == 0, result.stderr
    assert "^|^_GOOGLE_OAUTH_CLIENT_ID=|_BOOTSTRAP_OPS_EMAILS=" in args


def test_prod_needs_a_tag_and_uses_the_promote_config(sandbox):
    refused, _ = submit(sandbox, "prod")
    assert refused.returncode != 0
    result, args = submit(sandbox, "prod", "build-7")
    assert result.returncode == 0, result.stderr
    assert "infra/gcp/promote.yaml" in args
    assert args[-2].endswith("|_TAG=build-7")


def test_an_unknown_target_is_refused(sandbox):
    result, _ = submit(sandbox, "qa")
    assert result.returncode == 1 and "usage" in result.stderr


# ---- the build files pass the settings on --------------------------------------

@pytest.mark.parametrize("name", ["cloudbuild.yaml", "promote.yaml"])
def test_build_files_carry_the_auth_settings_into_the_deploy_step(name):
    text = (GCP / name).read_text()
    for key in ("GOOGLE_OAUTH_CLIENT_ID", "BOOTSTRAP_OPS_EMAILS", "DEMO_LOGIN_ENABLED"):
        assert f"_{key}:" in text, f"{name} has no _{key} substitution"
        assert f"- {key}=$_{key}" in text, f"{name} does not pass {key} to deploy.sh"


def test_seed_staging_runs_the_seed_in_the_staging_job_and_waits(sandbox):
    stub = sandbox / "bin" / "gcloud"
    result = subprocess.run([str(sandbox / "infra/gcp/seed-staging.sh")], capture_output=True,
                            text=True, check=False,
                            env={**os.environ, "PATH": f"{sandbox / 'bin'}:{os.environ['PATH']}"})
    assert result.returncode == 0, result.stderr
    args = (sandbox / "args.txt").read_text().split("\n")
    assert args[:3] == ["run", "jobs", "execute"]
    assert "fieldsure-migrate-staging" in args
    assert "--args=-m,services.core.db.seed" in args and "--wait" in args
    assert stub.exists()


def test_seed_staging_cannot_be_pointed_at_prod():
    text = (GCP / "seed-staging.sh").read_text()
    code = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    assert any(ln.strip() == "environment staging" for ln in code)
    assert not [ln for ln in code if "prod" in ln or '"$1"' in ln]


def test_the_web_image_is_built_pushed_and_deployed_with_the_core_host():
    root = Path(__file__).resolve().parents[2]
    build = (root / "infra/gcp/cloudbuild.yaml").read_text()
    deploy = (root / "infra/gcp/deploy.sh").read_text()
    assert "apps/web/Dockerfile" in build and "push-web" in build
    assert "fieldsure-web${ENV_SUFFIX}" in deploy and "CORE_HOST=" in deploy
    template = (root / "apps/web/nginx.conf.template").read_text()
    assert "${CORE_HOST}" in template and "$connection_upgrade" in template


resolve_mail = runpy.run_path(str(GCP / "mail_env.py"))["resolve"]
WEB_ORIGIN = "https://fieldsure-web-staging-123.asia-south1.run.app"


def existing_mail(**settings):
    return {"spec": {"template": {"spec": {"containers": [{"env": [
        {"name": key, "value": value} for key, value in settings.items()
    ]}]}}}}


def test_mail_config_uses_the_deployed_web_origin_and_preserves_previous_settings():
    settings = {"SMTP_HOST": "smtp.example.com", "SMTP_PORT": "587",
                "SMTP_FROM": "invites@example.com", "APP_PUBLIC_URL": "https://app.example.com"}
    prior = existing_mail(**settings, SMTP_PASSWORD="must-never-copy", OTHER="also-not-copied")
    assert resolve_mail([prior], {}, WEB_ORIGIN) == settings
    assert resolve_mail([], {}, WEB_ORIGIN)["APP_PUBLIC_URL"] == WEB_ORIGIN
    updated = resolve_mail(prior, {"SMTP_FROM": "new@example.com"}, WEB_ORIGIN)
    assert updated["SMTP_FROM"] == "new@example.com" and updated["SMTP_HOST"] == "smtp.example.com"
    disabled = resolve_mail(prior, {"SMTP_ENABLED": "false"}, WEB_ORIGIN)
    assert disabled["SMTP_HOST"] == ""


@pytest.mark.parametrize("settings", [
    {"SMTP_ENABLED": "yes"}, {"SMTP_ENABLED": "true"},
    {"APP_PUBLIC_URL": "http://localhost:5173"},
    {"APP_PUBLIC_URL": "https://localhost:5173"},
    {"APP_PUBLIC_URL": "https://app.example.com:notaport"},
    {"APP_PUBLIC_URL": "https://app.example.com:99999"},
    {"APP_PUBLIC_URL": "https://user:password@example.com"},
    {"APP_PUBLIC_URL": "https://example.com/login?token=x"},
    {"SMTP_HOST": "smtp.example.com", "SMTP_PORT": "25", "SMTP_FROM": "x@example.com"},
    {"SMTP_HOST": "smtp.example.com", "SMTP_FROM": "not-an-address"},
])
def test_mail_config_rejects_invalid_configuration_before_deploy(settings):
    with pytest.raises(ValueError):
        resolve_mail({}, settings, WEB_ORIGIN)


def test_submit_passes_only_nonsecret_mail_config_and_skips_local_url(sandbox):
    (sandbox / ".env").write_text(
        'SMTP_HOST=smtp.example.com\nSMTP_PORT=587\nSMTP_FROM=invites@example.com\n'
        'SMTP_USER=private-user\nSMTP_PASSWORD=private-password\n'
        'APP_PUBLIC_URL=http://localhost:5173\n')
    result, args = submit(sandbox, "staging")
    assert result.returncode == 0, result.stderr
    values = " ".join(args)
    assert "_SMTP_HOST=smtp.example.com" in values and "_SMTP_PORT=587" in values
    assert "_SMTP_FROM=invites@example.com" in values
    assert "APP_PUBLIC_URL" not in values
    assert "private-user" not in values and "private-password" not in values
    assert "_SMTP_PASSWORD" not in values and "_SMTP_USER" not in values


def test_submit_refuses_mail_config_substitution_injection(sandbox):
    result, args = submit(sandbox, "staging", env={"SMTP_HOST": "x|_TAG=other"})
    assert result.returncode != 0 and args == []


@pytest.mark.parametrize("name", ["cloudbuild.yaml", "promote.yaml"])
def test_build_files_carry_mail_configuration_but_not_credentials(name):
    text = (GCP / name).read_text()
    for key in ("SMTP_ENABLED", "SMTP_HOST", "SMTP_PORT", "SMTP_FROM", "APP_PUBLIC_URL"):
        assert f"_{key}:" in text and f"- {key}=$_{key}" in text
    assert "SMTP_PASSWORD" not in text and "SMTP_USER" not in text


def test_deploy_mail_binds_secrets_without_putting_values_in_env_file(sandbox):
    log = sandbox / "deploy.jsonl"
    stub = sandbox / "bin/gcloud"
    stub.write_text('''#!/usr/bin/env python3
import json, sys
from pathlib import Path
args=sys.argv[1:]
record={"args":args}
if "--env-vars-file" in args:
    record["env"]=json.loads(Path(args[args.index("--env-vars-file")+1]).read_text())
with open("''' + str(log) + '''", "a") as stream:
    stream.write(json.dumps(record)+"\\n")
if args[:2]==["projects","describe"]: print("123")
elif args[:3]==["run","services","list"]: print("[]")
elif args[:3]==["run","services","describe"]: print("https://service.example.com")
''')
    stub.chmod(0o755)
    curl = sandbox / "bin/curl"
    curl.write_text("#!/usr/bin/env bash\nexit 0\n")
    curl.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("SMTP_")
           and k != "APP_PUBLIC_URL"}
    env.update(PATH=f"{sandbox / 'bin'}:{env['PATH']}", SMTP_HOST="smtp.example.com",
               SMTP_PORT="587", SMTP_FROM="invites@example.com")
    result = subprocess.run([str(sandbox / "infra/gcp/deploy.sh"), "staging", "tag"],
                            env=env, text=True, capture_output=True, check=False)
    assert result.returncode == 0, result.stderr
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    core = next(call for call in calls if call["args"][:3] == ["run", "deploy", "fieldsure-core-staging"])
    assert "SMTP_USER=fieldsure-smtp-user-staging:latest" in " ".join(core["args"])
    assert "SMTP_PASSWORD=fieldsure-smtp-password-staging:latest" in " ".join(core["args"])
    assert "SMTP_PASSWORD" not in core["env"] and "SMTP_USER" not in core["env"]
    assert core["env"]["APP_PUBLIC_URL"] == WEB_ORIGIN
    assert core["env"]["SMTP_HOST"] == "smtp.example.com"


# ---- background delivery: the staging Scheduler sweep ----------------------------

def run_deploy(sandbox, target, mode, job_exists):
    """Run deploy.sh with a stub gcloud; returns (result, recorded gcloud calls, worker env)."""
    log = sandbox / "outbox.jsonl"
    log.unlink(missing_ok=True)
    stub = sandbox / "bin/gcloud"
    stub.write_text('''#!/usr/bin/env python3
import json, sys
from pathlib import Path
args=sys.argv[1:]
record={"args":args}
if "--env-vars-file" in args:
    record["env"]=json.loads(Path(args[args.index("--env-vars-file")+1]).read_text())
with open("''' + str(log) + '''", "a") as stream:
    stream.write(json.dumps(record)+"\\n")
if args[:2]==["projects","describe"]: print("123")
elif args[:3]==["run","services","list"]: print("[]")
elif args[:3]==["run","services","describe"]: print("https://service.example.com")
elif args[:3]==["scheduler","jobs","describe"]: sys.exit(0 if ''' + repr(job_exists) + ''' else 1)
''')
    stub.chmod(0o755)
    curl = sandbox / "bin/curl"
    curl.write_text("#!/usr/bin/env bash\nexit 0\n")
    curl.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("SMTP_")
           and k != "WORKER_OUTBOX_MODE"}
    env.update(PATH=f"{sandbox / 'bin'}:{env['PATH']}")
    if mode:
        env["WORKER_OUTBOX_MODE"] = mode
    result = subprocess.run([str(sandbox / "infra/gcp/deploy.sh"), target, "tag"], env=env,
                            text=True, capture_output=True, check=False)
    calls = ([json.loads(line) for line in log.read_text().splitlines()]
             if log.exists() else [])
    return result, calls


def scheduler_calls(calls):
    return [c["args"][1:3] for c in calls if c["args"][:1] == ["scheduler"]]


def worker_call(calls):
    return next(c for c in calls if c["args"][:3] == ["run", "deploy", "fieldsure-worker-staging"])


def test_scheduler_mode_creates_the_sweep_and_keeps_the_worker_cheap(sandbox):
    result, calls = run_deploy(sandbox, "staging", "scheduler", job_exists=False)
    assert result.returncode == 0, result.stderr
    worker = worker_call(calls)
    assert worker["env"]["OUTBOX_POLLER_ENABLED"] == "false"
    assert "TASKS_QUEUE_PATH" not in worker["env"]
    assert worker["args"][worker["args"].index("--min-instances") + 1] == "0"
    assert "--cpu-throttling" in worker["args"]
    create = next(c["args"] for c in calls if c["args"][:3] == ["scheduler", "jobs", "create"])
    assert create[3:5] == ["http", "fieldsure-outbox-sweep-staging"]
    assert create[create.index("--uri") + 1] == "https://fieldsure-worker-staging-123.asia-south1.run.app/tasks/reconcile"
    assert create[create.index("--schedule") + 1] == "* * * * *"
    assert create[create.index("--oidc-service-account-email") + 1].startswith(
        "fieldsure-tasks-invoker@")
    assert create[create.index("--oidc-token-audience") + 1] == (
        "https://fieldsure-worker-staging-123.asia-south1.run.app")


def test_scheduler_mode_updates_and_resumes_an_existing_sweep(sandbox):
    result, calls = run_deploy(sandbox, "staging", "scheduler", job_exists=True)
    assert result.returncode == 0, result.stderr
    assert ["jobs", "update"] in scheduler_calls(calls)
    assert ["jobs", "resume"] in scheduler_calls(calls)
    assert ["jobs", "create"] not in scheduler_calls(calls)


def test_off_mode_pauses_an_existing_sweep_and_creates_nothing(sandbox):
    result, calls = run_deploy(sandbox, "staging", None, job_exists=True)
    assert result.returncode == 0, result.stderr
    assert ["jobs", "pause"] in scheduler_calls(calls)
    assert ["jobs", "create"] not in scheduler_calls(calls)
    assert worker_call(calls)["env"]["OUTBOX_POLLER_ENABLED"] == "false"


def test_off_mode_without_a_sweep_touches_no_scheduler_job(sandbox):
    result, calls = run_deploy(sandbox, "staging", None, job_exists=False)
    assert result.returncode == 0, result.stderr
    assert scheduler_calls(calls) == [["jobs", "describe"]]


def test_prod_never_touches_scheduler_and_refuses_scheduler_mode(sandbox):
    result, calls = run_deploy(sandbox, "prod", None, job_exists=True)
    assert result.returncode == 0, result.stderr
    assert scheduler_calls(calls) == []
    refused, calls = run_deploy(sandbox, "prod", "scheduler", job_exists=False)
    assert refused.returncode == 1
    assert "staging only" in refused.stderr
    assert not any(c["args"][:2] == ["run", "deploy"] for c in calls)


def test_submit_passes_the_outbox_mode_for_staging_only(sandbox):
    result, args = submit(sandbox, "staging", env={"WORKER_OUTBOX_MODE": "scheduler"})
    assert result.returncode == 0, result.stderr
    assert args[args.index("--substitutions") + 1].endswith("|_WORKER_OUTBOX_MODE=scheduler")
    unset, args = submit(sandbox, "staging")
    assert "_WORKER_OUTBOX_MODE" not in args[args.index("--substitutions") + 1]
    for target in (("prod", "build-7"), ("staging", )):
        bad_env = {"WORKER_OUTBOX_MODE": "bogus" if target[0] == "staging" else "tasks"}
        refused, _ = submit(sandbox, *target, env=bad_env)
        assert refused.returncode == 1
