from jarvis_core.notices import NoticeBoard


def test_noticeboard_dedupes_and_redacts():
    now = [0.0]
    board = NoticeBoard(clock=lambda: now[0])
    first = board.post("your code 482913 arrived", "warn")
    assert "482913" not in first.text
    now[0] = 599
    assert board.post("your code 482913 arrived", "warn") is first
    assert len(board.recent()) == 1
    now[0] = 601
    board.post("your code 482913 arrived", "warn")
    assert len(board.recent()) == 2


def test_recent_newest_first_and_limited():
    board = NoticeBoard()
    for i in range(5):
        board.post(f"n{i}")
    assert [n.text for n in board.recent(2)] == ["n4", "n3"]


async def test_subscribe_receives_new_only():
    board = NoticeBoard()
    q = board.subscribe()
    board.post("a", "error", speak=True)
    board.post("a", "error", speak=True)
    n = q.get_nowait()
    assert (n.text, n.level, n.speak) == ("a", "error", True)
    assert q.empty()
