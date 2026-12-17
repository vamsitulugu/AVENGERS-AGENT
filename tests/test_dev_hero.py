import subprocess

import pytest

from team import dev_hero as d


class Core:
    answer = True

    def confirm(self, message):
        return self.answer


def git(path, *a):
    return subprocess.run(["git", *a], cwd=path, capture_output=True, text=True, check=True).stdout


@pytest.fixture
def project(tmp_path, monkeypatch):
    remote, work = tmp_path / "remote.git", tmp_path / "work"
    git(tmp_path, "init", "--bare", str(remote))
    git(tmp_path, "init", str(work))
    for k, v in (("user.email", "a@b.c"), ("user.name", "t")):
        git(work, "config", k, v)
    git(work, "remote", "add", "origin", str(remote))
    (work / "run_tests.py").write_text("print('1 passed')")
    git(work, "add", "-A")
    git(work, "commit", "-m", "start")
    (work / "new file.py").write_text("x = 1\n")
    monkeypatch.setenv("AVENGERS_DEV_REPO", str(work))
    monkeypatch.setattr(d, "_CORE", Core())
    return work


def count(work):
    return int(git(work, "rev-list", "--count", "HEAD"))


def test_ship(project):
    assert d.dev_ship().startswith("Committed and pushed")
    assert count(project) == 2 and d.changes() == []


def test_denied(project):
    d._CORE.answer = False
    assert d.dev_ship().startswith("DENIED") and count(project) == 1


def test_failing_tests_stop_it(project):
    (project / "run_tests.py").write_text("print('FAILED t.py::test_a - boom'); print('1 failed'); raise SystemExit(1)")
    out = d.dev_ship()
    assert "test_a" in out and count(project) == 1


@pytest.mark.parametrize("name,text", [(".env", "A=1"), ("brain_api.json.bak", "{}"), ("cfg.py", "K='sk-" + "a" * 30 + "'")])
def test_secrets_blocked(project, name, text):
    (project / name).write_text(text)
    assert d.dev_ship().startswith("BLOCKED") and count(project) == 1


def test_phrases():
    assert d.dev_fast("run my tests, and if they pass, commit and push")[0][1] == "dev_ship"
    assert d.dev_fast("commit and push with message Fix Hulk")[0][2] == {"message": "Fix Hulk"}
    assert d.dev_fast("run tests")[0][1] == "dev_test"
    assert d.dev_fast("push the chair") is None
