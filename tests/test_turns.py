"""The background stands aside while the window draws."""

import time
from threading import Thread

from ff4workshop.ui.turns import Turns


def test_turns():
    turns, worked, over = Turns(), [], []

    def work() -> None:
        while not over:
            turns.wait()
            worked.append(time.perf_counter())
            time.sleep(0.001)

    thread = Thread(target=work)
    thread.start()
    try:
        time.sleep(0.05)
        assert len(worked) > 5
        turns.take()
        time.sleep(0.01)
        before = len(worked)
        time.sleep(0.03)
        assert len(worked) - before <= 1
        turns.give(0.03)
        given = time.perf_counter()
        time.sleep(0.06)
        there = [one - given for one in worked if one > given]
        assert there and not [one for one in there if 0.032 < one < 0.06]
        turns.give()
        before = len(worked)
        time.sleep(0.05)
        assert len(worked) - before > 5
    finally:
        over.append(True)
        thread.join()
