from itertools import permutations
from uuid import UUID

import pytest

from app.modules.queue.selection import Candidate, choose

A, B, C, X, Y, Z = [UUID(int=n) for n in range(1, 7)]


def test_order_independent_of_sql_and_input_order():
    for order in permutations([A, B, C]):
        answers = dict.fromkeys(order, "SING")
        for requests in permutations([X, Y, Z]):
            options = {rid: Candidate(1, answers) for rid in requests}
            assert choose(options, {A: 1}, 2) == (X, [B, C])


def test_support_then_position_break_tie():
    options = {X: Candidate(2, {A: "SING", B: "LISTEN"}), Y: Candidate(1, {B: "SING"})}
    assert choose(options, {}, 1) == (X, [A])
    options[X].answers[C] = "NO"
    assert choose(options, {}, 1) == (Y, [B])


def test_fewer_credits_before_support_and_skipped_only_if_no_alternative():
    options = {X: Candidate(1, {A: "SING", B: "LISTEN"}), Y: Candidate(2, {C: "SING"})}
    assert choose(options, {A: 1}, 2) == (Y, [C])
    assert choose(options, {A: 1}, 2, Y) == (X, [A])
    del options[X]
    assert choose(options, {}, 1, Y) == (Y, [C])


def test_no_implicit_singer_and_limit():
    assert choose({}, {}, 1) is None
    assert choose({X: Candidate(1, {A: "NO", B: "LISTEN"}), Y: Candidate(2)}, {}, 1) is None
    with pytest.raises(ValueError):
        choose({}, {}, 0)
