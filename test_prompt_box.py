"""A message Ulak sends must reach the agent as itself: never held in the input box, never glued to the next one.

Seen 03.12: a Claude hook refused a message (cold cache), Claude Code put the text back in the input box, Ulak said "Sent",
and the next message was typed behind the leftover and went out as one. These tests drive a fake Herdr that keeps a real
input box, so a leftover really does get the next message appended to it.
"""
import asyncio
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import core

with patch.object(Path, "read_text", side_effect=FileNotFoundError):
    import app as api

REASON = ["🧊 Önbellek soğudu (~755 dk boşta, 152k token baştan yazılacak).",
          "→ /clear yaz; yeni oturum notu kendisi yollar, mesajını tekrar gönder.",
          "→ Bu oturumda devam etmek istersen aynı mesajı bir daha gönder (bir kez engellenir)."]
RULE = "─" * 150


class Box:
    """Claude Code's screen: what the agent printed, then the input box between two rules."""

    def __init__(self, mode="ok"):
        self.box, self.submitted, self.keys, self.mode, self.refusal, self.reads = "", [], [], mode, "", 0
        self.hook_armed = False
        self.slow_reads = 0

    def screen(self):
        self.reads += 1
        if self.mode == "slow" and self.box and self.reads > self.slow_reads and self.pending_slow:
            self.submit()
        lines = ["● earlier answer", ""]
        if self.refusal:
            lines += ["● UserPromptSubmit operation blocked by hook:"] + ["  " + r for r in REASON] + ["  Original prompt: " + self.refusal, ""]
        box = self.box.split("\n") if self.box else [""]
        lines += [RULE, "❯ " + box[0]] + ["  " + b for b in box[1:]] + [RULE, "  Haiku 5.5/medium | ctx 8% 83k", "  ⏵⏵ auto mode on"]
        return "\n".join(lines)

    pending_slow = False

    def submit(self):
        if self.hook_armed:
            self.hook_armed = False
            self.refusal = self.box  # Claude Code gives the text back to the box and prints the hook's reason
            return
        self.submitted.append(self.box)
        self.box, self.refusal, self.pending_slow = "", "", False

    async def call(self, method, params=None):
        if method == "agent.get":
            return {"agent": {"pane_id": "w9:p1", "agent": "claude", "agent_status": "working"}}
        if method == "agent.prompt":
            self.box += params["text"]
            if self.mode == "lost":  # the Enter never arrived
                self.mode = "ok"
            elif self.mode == "slow":
                self.pending_slow, self.reads = True, 0
            else:
                self.submit()
            return {"agent": {"agent_status": "working"}}
        if method == "agent.read":
            return {"read": {"text": self.screen()}}
        if method == "agent.send_keys":
            self.keys.append(params["keys"])
            for k in params["keys"]:
                if k == "Enter" and self.box:
                    self.submit()
                if k == "ctrl+u":
                    self.box = self.box.rsplit("\n", 1)[0] if "\n" in self.box else ""
            return {"type": "ok"}
        return {}

    async def subscribe(self, subscriptions):
        return None


@pytest.fixture
def rig(monkeypatch):
    def make(mode="ok", agent="claude"):
        fake = Box(mode)
        monkeypatch.setattr(api, "client", fake)
        monkeypatch.setattr(api, "allowed_login", "user@example.test")
        card = {"pane_id": "w9:p1", "status": "working", "agent": agent, "project": "x", "since": 0, "bucket": "working"}
        monkeypatch.setattr(api, "sessions", {"w9:p1": card})
        monkeypatch.setattr(api, "pane_ids", {"w9:p1"})
        monkeypatch.setattr(api, "STATE", Path(tempfile.mkdtemp()))
        monkeypatch.setattr(api, "PROMPT_SETTLE", 0.05)
        monkeypatch.setattr(api, "PROMPT_POLL", 0.005)
        monkeypatch.setattr(api, "track_delivery", lambda *a: None)
        return fake, TestClient(api.app), {"Tailscale-User-Login": "user@example.test"}
    return make


def send(c, h, text, id=None):
    return c.post("/api/sessions/w9:p1/prompt", headers=h, json={"text": text, **({"id": id} if id else {})})


# --- reading the screen -----------------------------------------------------------------------------------------

def test_the_input_box_is_what_sits_between_the_last_two_rules():
    b = Box()
    assert core.claude_input_box(b.screen()) == ""
    b.box = "ilk satır\nikinci satır"
    assert core.claude_input_box(b.screen()) == "ilk satır\nikinci satır"


def test_a_screen_with_no_input_box_has_no_text_in_it():
    assert core.claude_input_box("Do you want to proceed?\n ❯ 1. Yes\n   2. No\n") == ""
    assert core.claude_input_box("") == ""


def test_the_hook_refusal_is_read_off_the_screen_with_its_reason():
    b = Box()
    assert core.hook_refusal(b.screen()) == ""
    b.refusal = "merhaba"
    reason = core.hook_refusal(b.screen())
    assert reason.startswith("🧊 Önbellek soğudu") and "bir kez engellenir" in reason and "Original prompt" not in reason


def test_only_the_newest_refusal_counts():
    b = Box()
    b.refusal = "eski"
    first = b.screen()
    older = first.split("\n")
    screen = "\n".join(older[:2] + ["● UserPromptSubmit operation blocked by hook:", "  eski neden", "  Original prompt: x", ""] + older[2:])
    assert core.hook_refusal(screen) == REASON[0] + "\n" + REASON[1] + "\n" + REASON[2]


def test_our_text_in_the_box_is_found_even_behind_a_leftover_and_across_wrapped_lines():
    assert core.typed_in_box("merhaba dünya", "merhaba dünya")
    assert core.typed_in_box("eski metinmerhaba dünya", "merhaba dünya")
    assert core.typed_in_box("merhaba\ndünya", "merhaba dünya")
    assert not core.typed_in_box("", "merhaba dünya")
    assert not core.typed_in_box("başka bir şey", "merhaba dünya")
    assert not core.typed_in_box('Try "fix typecheck errors"', "merhaba")


# --- sending ----------------------------------------------------------------------------------------------------

def test_an_ordinary_send_presses_nothing_more(rig):
    fake, c, h = rig("ok")
    assert send(c, h, "selam").status_code == 200
    assert fake.submitted == ["selam"] and fake.keys == []


def test_text_that_shows_for_a_moment_before_it_is_taken_is_not_pressed_again(rig):
    fake, c, h = rig("slow")
    fake.slow_reads = 2
    assert send(c, h, "selam").status_code == 200
    assert fake.submitted == ["selam"] and fake.keys == []


def test_an_enter_that_never_arrived_is_pressed_once_more(rig):
    fake, c, h = rig("lost")
    assert send(c, h, "çok teknik gerek yok bence").status_code == 200
    assert fake.submitted == ["çok teknik gerek yok bence"] and fake.keys == [["Enter"]]


def test_a_message_the_hook_refused_is_cleared_and_reported_not_sent_and_not_pressed_again(rig):
    fake, c, h = rig("ok")
    fake.hook_armed = True
    r = send(c, h, "çok teknik gerek yok bence", id="aaaaaaaa1")
    assert r.status_code == 409 and "Önbellek soğudu" in r.json()["detail"] and "bir kez engellenir" in r.json()["detail"]
    assert fake.submitted == [] and fake.box == ""  # nothing went out, nothing is left to be glued to the next message
    assert ["Enter"] not in fake.keys  # the guard is Taha's warning: Ulak does not walk round it
    again = send(c, h, "çok teknik gerek yok bence", id="aaaaaaaa1")  # the phone's "try again" carries the same name
    assert again.status_code == 200 and fake.submitted == ["çok teknik gerek yok bence"]


def test_the_message_after_a_refused_one_is_not_glued_to_it(rig):
    """The 03.12 failure itself: refused, then another message."""
    fake, c, h = rig("ok")
    fake.hook_armed = True
    assert send(c, h, "çok teknik gerek yok bence").status_code == 409
    assert send(c, h, "mevcutta işi biten oturumlar devir yazıp kapansın").status_code == 200
    assert fake.submitted == ["mevcutta işi biten oturumlar devir yazıp kapansın"]


def test_three_messages_in_a_row_each_arrive_whole_once(rig):
    fake, c, h = rig("ok")
    fake.hook_armed = True  # the first is refused, the phone sends it again with the others
    texts = ["bir", "iki", "üç"]
    first = send(c, h, texts[0], id="m00000001")
    assert first.status_code == 409
    for i, t in enumerate(texts):
        assert send(c, h, t, id=f"m0000000{i + 1}").status_code == 200
    assert fake.submitted == texts and fake.box == ""


def test_a_multi_line_leftover_is_cleared_to_the_end(rig):
    fake, c, h = rig("ok")
    fake.hook_armed = True
    assert send(c, h, "satır bir\nsatır iki\nsatır üç").status_code == 409
    assert fake.box == ""


def test_other_agents_and_unreadable_screens_are_left_alone(rig):
    fake, c, h = rig("ok", agent="codex")
    assert send(c, h, "selam").status_code == 200 and fake.reads == 0
    fake, c, h = rig("ok")

    async def broken(method, params=None):
        if method == "agent.read":
            raise api.HerdrUnavailable()
        return await Box.call(fake, method, params)
    fake.call = broken
    assert send(c, h, "selam").status_code == 200  # cannot look, so the send stands as it always did


def test_quick_send_is_checked_the_same_way(rig):
    fake, c, h = rig("ok")
    api.sessions["w9:p1"]["quick"] = True
    fake.hook_armed = True
    r = c.post("/api/quick", headers=h, json={"text": "selam"})
    assert r.status_code == 409 and fake.box == ""
