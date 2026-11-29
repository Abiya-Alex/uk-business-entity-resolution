from scripts.phase_e_benchmark import digest, summarize, wait


def test_digest_is_deterministic():
    assert digest({'b': 2, 'a': 1}) == digest({'a': 1, 'b': 2})
    assert digest([1]) != digest([2])


def test_resource_summary():
    assert summarize({'cpu': [1, 3, 2], 'empty': []}) == {'cpu': {'median': 2, 'max': 3}}


def test_readiness_returns_result():
    assert wait(lambda: {'ready': True}, timeout=1) == {'ready': True}
