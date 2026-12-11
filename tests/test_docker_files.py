import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_compose_publishes_only_localhost_and_has_fallback_build():
    compose = read("docker-compose.yml")
    assert re.findall(r'^\s*-\s*"?([^"\n]*:\d+:\d+)"?\s*$', compose, re.M) == ["127.0.0.1:8080:8080"]
    assert "image: ${SWITCH_IMAGE:-ghcr.io/vgeroutskis/switch-cart-hunter:latest}" in compose
    assert re.search(r"^\s*build:\s*\.\s*$", compose, re.M)
    assert "./data:/data" in compose
    assert "restart: unless-stopped" in compose
    assert re.search(r"shm_size:\s*\S+", compose)
    assert re.search(r"^\s*init:\s*true\b", compose, re.M)
    assert re.search(r'^\s*-\s*"host\.docker\.internal:host-gateway"', compose, re.M)  # FreeLLMAPI on the host


def test_compose_does_not_set_tz():
    # TZ comes from the data-dir .env; an OS-level TZ would override it
    assert not re.search(r"\bTZ\b", read("docker-compose.yml"))
    assert not re.search(r"^\s*ENV\b.*\bTZ=", read("Dockerfile"), re.M)


def test_dockerfile_runtime_contract():
    df = read("Dockerfile")
    assert re.search(r"^FROM python:3\.12-slim", df, re.M)
    assert "playwright install" in df and "PLAYWRIGHT_BROWSERS_PATH" in df
    assert "SWITCH_DATA_DIR=/data" in df and "SWITCH_HOST=0.0.0.0" in df
    assert re.search(r"^VOLUME \[?\"?/data", df, re.M)
    assert re.search(r"^EXPOSE 8080", df, re.M)
    assert re.search(r"^HEALTHCHECK\b", df, re.M)
    assert re.search(r'^ENTRYPOINT \["python", "-m", "switch_cart_hunter"\]', df, re.M)
    assert re.search(r"^USER (app|1000)\b", df, re.M)


def test_dockerignore_excludes_private_data():
    lines = read(".dockerignore").split()
    for entry in ("data/", ".env", "*.db*", ".git", ".superpowers", "tests/fixtures/raw", "**/__pycache__", "images/"):
        assert entry in lines


def test_requirements_match_pipfile():
    pipfile = read("Pipfile").split("[dev-packages]")[0]
    want = {}
    for m in re.finditer(r'^([\w.-]+)\s*=\s*(?:"==([\d.]+)"|\{version = "==([\d.]+)")', pipfile, re.M):
        want[m.group(1).lower()] = m.group(2) or m.group(3)
    got = {m.group(1).lower(): m.group(2) for m in re.finditer(r"^([\w.-]+)(?:\[[^\]]*\])?==([\d.]+)\s*$", read("requirements.txt"), re.M)}
    assert want and got == want


def test_workflow_shape():
    wf = read(".github/workflows/docker.yml")
    assert re.search(r"^  test:", wf, re.M) and re.search(r"^  image:", wf, re.M)
    assert re.search(r"^    needs: test\s*$", wf, re.M)
    assert "platforms: linux/amd64,linux/arm64" in wf
    assert re.search(r"packages:\s*write", wf)
    assert re.search(r"branches:\s*\[main\]", wf) and re.search(r"tags:\s*\[\"?v\*\"?\]", wf)
    assert "playwright install --with-deps chromium" in wf
    assert "ghcr.io/${{ github.repository_owner }}/switch-cart-hunter" in wf
    assert re.search(r"pull_request:", wf) and re.search(r"^    if: github\.event_name == 'push'", wf, re.M)  # PRs run tests only
    assert "pytest -q -rs" in wf and "SWITCH_REQUIRE_BROWSER" in wf
    assert re.search(r"registry:\s*ghcr\.io", wf) and "secrets.GITHUB_TOKEN" in wf
    assert "type=raw,value=latest" in wf and "type=semver,pattern={{version}}" in wf
    assert "org.opencontainers.image.source=" in wf
