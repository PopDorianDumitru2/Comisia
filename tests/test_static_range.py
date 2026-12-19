from comisia_live.token_server import byte_range


def test_byte_range():
    assert byte_range(None, 100) is None
    assert byte_range("bytes=0-1", 100) == (0, 1)
    assert byte_range("bytes=10-", 100) == (10, 99)
    assert byte_range("bytes=90-500", 100) == (90, 99)
    assert byte_range("bytes=-5", 100) == (95, 99)
    assert byte_range("bytes=100-", 100) == ()
    assert byte_range("bytes=-0", 100) == ()
    assert byte_range("bytes=5-2", 100) is None
    assert byte_range("garbage", 100) is None
