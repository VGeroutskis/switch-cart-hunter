"""Guards the published repo: no personal data, no secrets, required open-source files, docs in sync with the code."""
import re
import subprocess
import sys
from pathlib import Path

from switch_cart_hunter.ai import providers

ROOT = Path(__file__).resolve().parents[1]
SELF = "tests/test_repo_hygiene.py"
PERSONAL_PATH = re.compile(r"/home/[a-z]|/Users/[A-Za-z]|[A-Z]:\\{1,2}Users")
SECRET = re.compile(r"\b(?:c?sk)-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}|gsk_[A-Za-z0-9]{20,}|\d{8,10}:[A-Za-z0-9_-]{30,}")


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [p for p in out.splitlines() if (ROOT / p).is_file()]


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_no_user_data_tracked():
    bad = [p for p in tracked() if re.search(r"\.db($|-|\.bak)|(^|/)\.env$|^data/|(^|/)profile/", p)]
    assert not bad


def test_no_personal_paths_or_secrets():
    hits = []
    for p in tracked():
        if p == SELF:
            continue
        text = (ROOT / p).read_bytes().decode("utf-8", "ignore")
        if PERSONAL_PATH.search(text) or SECRET.search(text):
            hits.append(p)
    assert not hits


def test_open_source_files_present():
    for p in ("LICENSE", "CONTRIBUTING.md", "SECURITY.md", "AGENTS.md", "CLAUDE.md", ".github/pull_request_template.md",
              ".github/ISSUE_TEMPLATE/bug_report.md", ".github/ISSUE_TEMPLATE/feature_request.md", "docs/screenshot.png"):
        assert (ROOT / p).is_file(), p
    assert "@AGENTS.md" in read("CLAUDE.md")
    agents = read("AGENTS.md")
    assert all(w in agents for w in (".env", "data/", "pytest", "απόλυτ"))


def env_names() -> set[str]:
    names = set()
    for rel in ("switch_cart_hunter/config.py", "switch_cart_hunter/ai/providers.py", "switch_cart_hunter/ai/retrieval.py"):
        names |= set(re.findall(r"(?:environ\.get|getenv|env_int)\(\s*\"([A-Z][A-Z0-9_]+)\"", read(rel)))
    names |= set(providers._AI_PROVIDER_KEYS.values())
    names |= {f"SWITCH_AI_{p.upper()}_RPM" for p in providers._AI_PROVIDER_RPM_DEFAULTS}
    return names


def test_every_env_var_is_in_env_example():
    example = read(".env.example")
    assert len(env_names()) > 15  # the regex must keep finding them
    # SWITCH_DATA_DIR is OS-env only, so .env.example just documents it in a comment
    assert [n for n in sorted(env_names() - {"SWITCH_DATA_DIR"}) if not re.search(rf"^#? ?{n}=", example, re.M)] == []
    assert "SWITCH_DATA_DIR" in example


def test_every_cli_flag_is_in_readme(tmp_path):
    env = {"SWITCH_DATA_DIR": str(tmp_path), "PATH": "/usr/bin:/bin"}
    help_text = subprocess.run([sys.executable, "-m", "switch_cart_hunter", "--help"], cwd=ROOT, env=env, capture_output=True, text=True, check=True).stdout
    flags = set(re.findall(r"--[a-z][a-z0-9-]+", help_text)) - {"--help"}
    assert len(flags) >= 10
    readme = read("README.md")
    assert [f for f in sorted(flags) if f not in readme] == []
