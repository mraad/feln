import importlib.util
import pathlib


def test_literals_compare_numbers_numerically() -> None:
    spec = importlib.util.spec_from_file_location(
        "humanize", pathlib.Path(__file__).parents[1] / "scripts" / "humanize.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    src = "quantity is less than 4.0 and name is 'ROMA' within 1.5 kilometers"
    assert mod.literals(src) <= mod.literals("under 4 for 'ROMA', 1.50 km away")
    assert not mod.literals(src) <= mod.literals("under 5 for 'ROMA', 1.5 km away")
    assert not mod.literals(src) <= mod.literals("under 4 for 'Roma', 1.5 km away")
    assert mod.literals(src) <= mod.literals("isn't over 4 for 'ROMA', within 1.5.")
    assert mod.literals("status is not 'N'") <= mod.literals("status isn't 'N'.")


def test_keeps_literals_rejects_added_or_sign_flipped_values() -> None:
    spec = importlib.util.spec_from_file_location(
        "humanize", pathlib.Path(__file__).parents[1] / "scripts" / "humanize.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.keeps_literals("depth below 4", "depths under 4.0")
    assert not mod.keeps_literals("depth below 4", "depth below 4 or above 9")
    assert not mod.keeps_literals("depth below -4", "depth below 4")
    assert mod.keeps_literals("depth below -4", "depths under -4.0")


def test_call_speaks_openai_when_host_ends_in_v1(monkeypatch) -> None:
    import io
    import json

    spec = importlib.util.spec_from_file_location(
        "humanize", pathlib.Path(__file__).parents[1] / "scripts" / "humanize.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    seen = []

    def fake(req, timeout):
        seen.append((req.full_url, json.loads(req.data)))
        content = json.dumps({"items": [{"id": 7, "text": " Wells near 'X' "}]})
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": content}}]}).encode())

    monkeypatch.setattr(mod.urllib.request, "urlopen", fake)
    assert mod.call("m", "http://h:8000/v1", [{"id": 7}], 5) == {7: "Wells near 'X'"}
    url, body = seen[0]
    assert url == "http://h:8000/v1/chat/completions"
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["response_format"]["json_schema"]["schema"] == mod.SCHEMA


def test_unreachable_server_writes_no_checkpoint(tmp_path, monkeypatch) -> None:
    import json
    import sys

    import pytest

    spec = importlib.util.spec_from_file_location(
        "humanize", pathlib.Path(__file__).parents[1] / "scripts" / "humanize.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    src = tmp_path / "in.json"
    src.write_text(json.dumps([{"text": "wells", "meta": {"layers": ["Wells"]}}]))

    def down(*a):
        raise OSError("connection refused")

    monkeypatch.setattr(mod, "call", down)
    monkeypatch.setattr(sys, "argv", ["h", str(src), "-o", str(tmp_path / "out.json")])
    with pytest.raises(RuntimeError, match="no answer"):
        mod.main()
    assert not list((tmp_path / "out.json.batches").rglob("*.json"))
