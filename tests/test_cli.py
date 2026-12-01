from inboxlink import cli
from inboxlink.store import MemoryStore


def test_cli_status_not_connected(monkeypatch, capsys):
    monkeypatch.setattr(cli, "get_store", lambda kind: MemoryStore())
    assert cli.main("icloud", ["--user", "carol", "status"]) == 0
    assert "not connected" in capsys.readouterr().out


def test_cli_error_exit_code_and_hint(monkeypatch, capsys):
    monkeypatch.setattr(cli, "get_store", lambda kind: MemoryStore())
    code = cli.main("gmail", ["--user", "alice", "inbox"])
    err = capsys.readouterr().err
    assert code == 3 and "No Google Gmail connection" in err and "connect" in err


def test_cli_invalid_user(monkeypatch, capsys):
    monkeypatch.setattr(cli, "get_store", lambda kind: MemoryStore())
    assert cli.main("outlook", ["--user", "bad user", "status"]) == 2


def test_generic_entry_point(monkeypatch, capsys):
    monkeypatch.setattr(cli, "get_store", lambda kind: MemoryStore())
    assert cli.main(None, ["outlook", "--user", "u", "status"]) == 0
