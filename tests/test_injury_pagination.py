import json
from src import injury_bot


def test_large_injury_report_paginated_and_confirmed_parts_skipped(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rows = [{"id": i} for i in range(65)]
    rendered = []
    sent = []

    def render(title, batch, data, fixtures):
        rendered.append([row["id"] for row in batch])
        return [object()] * ((len(batch) + 2) // 3)

    def send(images, caption, identity, webhook, journal):
        assert len(images) <= 10
        sent.append((identity, caption))
        journal.parent.mkdir(exist_ok=True)
        prior = json.loads(journal.read_text()) if journal.exists() else {}
        prior[identity] = {"message_id": str(len(sent))}
        journal.write_text(json.dumps(prior))
        return str(len(sent)), True

    injury_bot.publish_branded_injury_batches(rows, {}, [], 15, "injury:15:v1", render, send)
    assert [len(batch) for batch in rendered] == [30, 30, 5]
    assert [i for batch in rendered for i in batch] == list(range(65))
    assert "part 3/3" in sent[-1][1]
    injury_bot.publish_branded_injury_batches(rows, {}, [], 15, "injury:15:v1", render, send)
    assert len(sent) == len(rendered) == 3


def test_small_report_keeps_original_receipt_identity(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    identities = []
    def send(images, caption, identity, webhook, journal):
        identities.append(identity)
        return "1", True
    injury_bot.publish_branded_injury_batches([{"id": 1}], {}, [], 15, "injury:15:v1",
                                              lambda *args: [object()], send)
    assert identities == ["injury:15:v1"]
