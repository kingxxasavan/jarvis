"""The voice loop: mic events to the core, replies to the speaker, barge-in, outages."""
from __future__ import annotations

import asyncio

import numpy as np

from jarvis_agent.audio.listener import BargeIn, UtteranceReady, WakeHeard
from jarvis_agent.voice_loop import OFFLINE_LINE, VoiceLoop
from jarvis_shared.protocol import Interrupt, Notice, ReplyChunk, Utterance, VoiceRole


class FakeLink:
    def __init__(self) -> None:
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.sent: list = []
        self.voice_active = True
        self.connected = True

    async def send(self, msg) -> bool:
        if not self.connected:
            return False
        self.sent.append(msg)
        return True


class FakeVoice:
    def __init__(self) -> None:
        self.said: list[str] = []

    def synth(self, text: str):
        self.said.append(text)
        return np.full(100, 0.1, dtype=np.float32), 22050


class FakePlayer:
    def __init__(self) -> None:
        self.played = 0
        self.stops = 0
        self.is_playing = False

    def play(self, samples, rate) -> None:
        self.played += 1
        self.is_playing = True

    def stop(self) -> None:
        self.stops += 1
        self.is_playing = False


class FakeListener:
    def __init__(self, events=None) -> None:
        self.frames = 0
        self.events = events or []

    def on_frame(self, frame, now):
        self.frames += 1
        return self.events


class Clock:
    def __init__(self) -> None:
        self.now = 50.0

    def __call__(self) -> float:
        return self.now


def make(listener=None):
    link, voice, player, clock = FakeLink(), FakeVoice(), FakePlayer(), Clock()
    loop = VoiceLoop(link, listener or FakeListener(), voice, player, device_id="pc", clock=clock)
    return loop, link, voice, player, clock


def utterances(link):
    return [m for m in link.sent if isinstance(m, Utterance)]


async def ask(loop, link, text="what is due", wake=True, ended_at=49.0) -> str:
    await loop.handle_events([UtteranceReady(text=text, wake=wake, ended_at=ended_at)])
    return utterances(link)[-1].utterance_id


def chunk(utt: str, text: str, reply: str = "r1", final: bool = False) -> ReplyChunk:
    return ReplyChunk(reply_id=reply, utterance_id=utt, text=text, final=final)


async def test_utterance_is_sent_with_device_and_wake():
    loop, link, *_ = make()
    await ask(loop, link, "what do you know about Deval", wake=True)
    u = utterances(link)[0]
    assert (u.device_id, u.text, u.wake) == ("pc", "what do you know about Deval", True)
    assert u.utterance_id


async def test_reply_chunks_are_spoken_in_order():
    loop, link, voice, player, _ = make()
    utt = await ask(loop, link)
    await loop.handle_message(chunk(utt, "Your essay is due Friday."))
    await loop.handle_message(chunk(utt, "Shall I open it?"))
    await loop.handle_message(chunk(utt, "", final=True))
    assert voice.said == ["Your essay is due Friday.", "Shall I open it?"]
    assert player.played == 2


async def test_barge_in_stops_the_voice_and_interrupts_the_reply():
    loop, link, voice, player, _ = make()
    utt = await ask(loop, link)
    await loop.handle_message(chunk(utt, "A very long answer."))
    await loop.handle_events([BargeIn()])
    assert player.stops == 1
    assert link.sent[-1] == Interrupt(device_id="pc", reply_id="r1")
    await loop.handle_message(chunk(utt, "More of the old answer."))
    assert voice.said == ["A very long answer."]


async def test_barge_in_with_nothing_playing_sends_no_interrupt():
    loop, link, _, player, _ = make()
    await loop.handle_events([BargeIn()])
    assert player.stops == 1
    assert not [m for m in link.sent if isinstance(m, Interrupt)]


async def test_reply_to_an_older_utterance_is_dropped():
    loop, link, voice, _, _ = make()
    old = await ask(loop, link, "first")
    new = await ask(loop, link, "actually, second")
    await loop.handle_message(chunk(old, "Answer to first.", reply="r1"))
    await loop.handle_message(chunk(new, "Answer to second.", reply="r2"))
    assert voice.said == ["Answer to second."]


async def test_offline_utterance_gets_a_spoken_answer():
    loop, link, voice, _, _ = make()
    link.connected = False
    await loop.handle_events([UtteranceReady(text="hello", wake=True, ended_at=1.0)])
    assert voice.said == [OFFLINE_LINE]


async def test_server_notice_spoken_only_when_asked():
    loop, _, voice, _, _ = make()
    await loop.handle_message(Notice(text="Quiet one.", level="info", speak=False))
    await loop.handle_message(Notice(text="Ollama refused the key, sir.", level="error", speak=True))
    assert voice.said == ["Ollama refused the key, sir."]


async def test_link_notice_is_spoken():
    loop, _, voice, _, _ = make()
    loop.notice("Back online.")
    await asyncio.sleep(0.05)
    assert voice.said == ["Back online."]


async def test_not_the_voice_owner_ignores_the_mic_and_goes_quiet():
    listener = FakeListener([WakeHeard()])
    loop, link, _, player, _ = make(listener)
    await loop.process_frame(np.zeros(512, dtype=np.float32), 1.0)
    assert listener.frames == 1
    await loop.handle_message(VoiceRole(active=False))
    link.voice_active = False
    await loop.process_frame(np.zeros(512, dtype=np.float32), 1.1)
    assert listener.frames == 1
    assert player.stops == 1


async def test_latency_from_end_of_speech_to_first_audio():
    loop, link, _, _, clock = make()
    utt = await ask(loop, link, ended_at=10.0)
    clock.now = 11.2
    await loop.handle_message(chunk(utt, "First sentence."))
    clock.now = 12.0
    await loop.handle_message(chunk(utt, "Second sentence."))
    assert [round(ms) for ms in loop.latencies_ms] == [1200]


async def test_run_feeds_frames_and_messages():
    listener = FakeListener()
    loop, link, voice, _, _ = make(listener)
    frames: asyncio.Queue = asyncio.Queue()
    task = asyncio.create_task(loop.run(frames))
    frames.put_nowait((np.zeros(512, dtype=np.float32), 1.0))
    link.inbox.put_nowait(Notice(text="Hello.", level="info", speak=True))
    for _ in range(100):
        if listener.frames and voice.said:
            break
        await asyncio.sleep(0.01)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert listener.frames == 1 and voice.said == ["Hello."]


async def test_sentence_being_made_when_he_barges_in_is_not_played():
    import threading

    loop, link, voice, player, _ = make()
    gate = threading.Event()
    plain = voice.synth

    def slow(text):
        gate.wait(2)
        return plain(text)

    voice.synth = slow
    utt = await ask(loop, link)
    speaking = asyncio.create_task(loop.handle_message(chunk(utt, "A long sentence.")))
    await asyncio.sleep(0.05)  # synthesis is under way
    await loop.handle_events([BargeIn()])
    gate.set()
    await speaking
    assert player.played == 0


async def test_a_failing_message_does_not_stop_the_loop():
    listener = FakeListener()
    loop, link, voice, _, _ = make(listener)
    calls = {"n": 0}
    plain = voice.synth

    def flaky(text):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("voice model hiccup")
        return plain(text)

    voice.synth = flaky
    frames: asyncio.Queue = asyncio.Queue()
    task = asyncio.create_task(loop.run(frames))
    link.inbox.put_nowait(Notice(text="One.", level="info", speak=True))
    link.inbox.put_nowait(Notice(text="Two.", level="info", speak=True))
    for _ in range(100):
        if voice.said:
            break
        await asyncio.sleep(0.01)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert voice.said == ["Two."]


async def test_speaking_covers_the_whole_reply_not_just_the_queue():
    loop, link, _, player, _ = make()
    assert not loop.speaking
    utt = await ask(loop, link)
    await loop.handle_message(chunk(utt, "First sentence."))
    player.is_playing = False  # the queue ran dry before the next sentence came
    assert loop.speaking
    await loop.handle_message(chunk(utt, "", final=True))
    assert not loop.speaking


async def test_speaking_while_a_sentence_is_being_made():
    import threading

    loop, _, voice, player, _ = make()
    gate = threading.Event()
    plain = voice.synth
    voice.synth = lambda text: (gate.wait(2), plain(text))[1]
    task = asyncio.create_task(loop.say("Back online."))
    await asyncio.sleep(0.05)
    assert loop.speaking and not player.is_playing
    gate.set()
    await task


async def test_barge_in_ends_speaking():
    loop, link, _, player, _ = make()
    utt = await ask(loop, link)
    await loop.handle_message(chunk(utt, "A long answer."))
    await loop.handle_events([BargeIn()])
    assert not loop.speaking


async def test_link_lines_are_not_spoken_by_the_quiet_machine():
    loop, link, voice, _, _ = make()
    link.voice_active = False  # the Lenovo while the PC has the voice
    loop.notice("I've lost the server, sir. Still trying.")
    await asyncio.sleep(0.05)
    assert voice.said == []


async def test_wire_makes_the_listener_follow_the_loops_speaking_state():
    from jarvis_agent.voice_loop import wire

    class L:
        playing = staticmethod(lambda: False)

    listener = L()
    link, voice, player = FakeLink(), FakeVoice(), FakePlayer()
    loop = wire(link, listener, voice, player, device_id="pc")
    utt = await ask(loop, link)
    await loop.handle_message(chunk(utt, "Hello."))
    player.is_playing = False
    assert listener.playing() is True
