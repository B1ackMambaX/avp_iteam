import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
import run_load as load


@pytest.fixture
def stand(tmp_path, monkeypatch):
    state = {"contracts": 1000000, "operationsByStatus": {"AUTO_MAPPED": 10000}}
    report = {"total": 10000, "chaos": {"total": 0}}
    posts = []

    def request(path, method="GET"):
        if method == "POST":
            posts.append(path)
            if path == "/api/demo/reset":
                assert (tmp_path / "demo.before.json").exists()
                return {"operations": 10000}
            return {"intake": 10000, "mapped": 10000, "parser": "NLP", "nlpDone": 10000,
                    "stats": state}
        return state if path == "/api/pipeline/stats" else report

    monkeypatch.setattr(load, "OUT", str(tmp_path))
    monkeypatch.setattr(load, "RUN_QUERY", "")
    monkeypatch.setattr(load, "call", request)
    monkeypatch.setattr(load, "nlp_health", lambda: {"status": "ok"})
    monkeypatch.setattr(load, "prom_max", lambda q: None)
    monkeypatch.setattr(sys, "argv", ["run_load.py", "demo", "10000"])
    monkeypatch.setenv("AVP_OVERWRITE", "0")
    monkeypatch.setenv("AVP_EXPECTED_CONTRACTS", "1000000")
    return state, report, posts


def test_wrong_size_never_posts(stand):
    state, report, posts = stand
    state["operationsByStatus"] = {"AUTO_MAPPED": 120000}
    report.update(total=100000, chaos={"total": 20000})
    with pytest.raises(SystemExit, match="STAND SIZE"):
        load.main()
    assert posts == []


def test_extra_operations_never_post(stand):
    state, _, posts = stand
    state["operationsByStatus"]["PENDING"] = 1
    with pytest.raises(SystemExit, match="STAND SIZE"):
        load.main()
    assert posts == []


def test_fast_run_and_backup(stand, tmp_path):
    load.main()
    assert stand[2] == ["/api/demo/reset", "/api/pipeline/run"]
    assert (tmp_path / "demo.json").exists()


def test_fresh_dataset_skips_reset(stand):
    stand[0]["operationsByStatus"] = {"PENDING": 10000}
    load.main()
    assert stand[2] == ["/api/pipeline/run"]


def test_missing_nlp_never_posts(stand, monkeypatch):
    monkeypatch.setattr(load, "nlp_health", lambda: {})
    with pytest.raises(SystemExit, match="NLP unavailable"):
        load.main()
    assert stand[2] == []
