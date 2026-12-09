"""The spine's journal routing: STAT: kept out of the journal, and the
per_episode policy (creature.toml reflect = "per_episode")."""
from types import SimpleNamespace

from instinct_and_soul.spine import SpineApp


def fake(per_episode):
    calls = {"stat": [], "msg": [], "req": [], "workers": 0, "scheduled": 0}
    loop = SimpleNamespace(
        add_stat=calls["stat"].append, add_message=calls["msg"].append,
        add_reflect_request=calls["req"].append)
    self = SimpleNamespace(
        loop=loop, per_episode=per_episode, log_msg=lambda *a, **k: None,
        run_worker=lambda coro, **k: (coro.close(),
                                      calls.__setitem__("workers", calls["workers"] + 1)),
        _episode_reflect=lambda n: SpineApp._episode_reflect(self, n),
        _schedule_reflect=lambda: calls.__setitem__("scheduled", calls["scheduled"] + 1))
    return self, calls


def test_stat_goes_to_record_not_journal():
    self, c = fake(per_episode=True)
    SpineApp._journal_line(self, "STAT: episode n=1 dur=40")
    assert c["stat"] == ["episode n=1 dur=40"] and c["msg"] == []


def test_per_episode_summons_on_episode_end_only():
    self, c = fake(per_episode=True)
    SpineApp._journal_line(self, "EPISODE: picked up")
    SpineApp._journal_line(self, "REFLECTION: I want to think")
    assert c["workers"] == 0 and c["req"] == []          # journalled, no summons
    SpineApp._journal_line(self, "EPISODE: #3 ends — 42s handled, now at rest on Z+")
    assert c["workers"] == 1
    assert len(c["msg"]) == 3                            # all three journalled


def test_creature_decides_by_default():
    self, c = fake(per_episode=False)
    SpineApp._journal_line(self, "EPISODE: #3 ends — 42s")
    assert c["workers"] == 0
    SpineApp._journal_line(self, "REFLECTION: something changed")
    assert c["req"] == ["something changed"] and c["scheduled"] == 1
