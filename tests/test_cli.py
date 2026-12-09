import pytest

from nextmove_ai.cli import main


def test_default_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    output = capsys.readouterr()
    assert "usage: nextmove" in output.out
    assert "discover" in output.out
    assert output.err == ""


def test_boards_lists_verified_sources_without_network(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["boards"]) == 0
    output = capsys.readouterr()
    assert "razorpaysoftwareprivatelimited" in output.out
    assert "https://jobs.lever.co/dnb" in output.out
    assert "https://jobs.ashbyhq.com/sarvam" in output.out
    assert output.err == ""


def test_unknown_argument_exits_with_usage_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as error:
        main(["--unknown"])

    assert error.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert "unrecognized arguments: --unknown" in output.err


def test_invalid_company_fails_before_discovery(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as error:
        main(["discover", "--company", "invalid-test-key"])

    assert error.value.code == 2
    assert "Unknown company board key" in capsys.readouterr().err


def test_invalid_directory_has_helpful_error(
    tmp_path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "invalid.toml"
    path.write_text("boards = []")
    with pytest.raises(SystemExit) as error:
        main(["boards", "--directory", str(path)])

    assert error.value.code == 2
    assert "Invalid board directory" in capsys.readouterr().err
