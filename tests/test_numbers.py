"""The four examples of Kokkie (decision B19) plus edge cases. Times in ms for readability."""

from clicker_server.numbers import Event, assemble, latest_choice

MS = 1000
FAR = 100_000 * MS   # "now" far in the future: everything is final


def ev(spec):
    """spec: list of (btn, down_ms, up_ms or None)."""
    out = []
    for btn, down, up in spec:
        out.append(Event("down", btn, down * MS))
        if up is not None:
            out.append(Event("up", btn, up * MS))
    return out


def digits(events, now=FAR):
    return [(n.digits, n.ts_us // MS) for n in assemble(events, now)]


def test_example_1_long_press_closes_the_number():
    # 1-down 1-up --- 2-down 2-up -- 3-down ----- 3-up
    assert digits(ev([(1, 0, 100), (2, 300, 400), (3, 600, 1300)])) == [("123", 0)]


def test_example_2_without_long_press_only_the_last_digit_counts():
    # same keys, but the gaps are longer than one second and nothing is long
    got = assemble(ev([(1, 0, 100), (2, 2000, 2100), (3, 4000, 4100)]), FAR)
    assert [(n.digits, n.ts_us // MS) for n in got] == [("1", 0), ("2", 2000), ("3", 4000)]
    assert latest_choice(got, 2).digits == "3"


def test_example_2_quick_short_presses_without_long_press_give_the_last_digit():
    # all within the gap, but nobody ends with a long press: the last digit alone
    got = assemble(ev([(1, 0, 100), (2, 300, 400), (3, 600, 700)]), FAR)
    assert [(n.digits, n.ts_us // MS) for n in got] == [("3", 600)]


def test_example_3_long_press_on_first_digit_ends_that_number():
    # 1-down ----- 1-up --- 2-down 2-up -- 3-down ----- 3-up
    got = digits(ev([(1, 0, 700), (2, 900, 1000), (3, 1200, 1900)]))
    assert got == [("1", 0), ("23", 900)]
    assert latest_choice(assemble(ev([(1, 0, 700), (2, 900, 1000), (3, 1200, 1900)]), FAR), 2).digits == "23"


def test_example_4_overlapping_presses():
    # 1-down - 2-down - 1-up -- 2-up -- 3-down ----- 3-up
    assert digits(ev([(1, 0, 200), (2, 100, 300), (3, 500, 1200)])) == [("123", 0)]


def test_live_view_shows_a_single_digit_until_the_number_is_complete():
    events = ev([(1, 0, 100), (2, 300, 400)])
    live = assemble(events, 500 * MS)
    assert [(n.digits, n.final) for n in live] == [("2", False)]      # provisional
    events += ev([(3, 600, 1300)])
    assert [(n.digits, n.final) for n in assemble(events, 1400 * MS)] == [("123", True)]


def test_number_becomes_final_after_the_gap():
    events = ev([(4, 0, 100)])
    assert not assemble(events, 900 * MS)[0].final
    assert assemble(events, 1200 * MS)[0].final


def test_button_still_held_counts_as_long_once_long_enough():
    events = [Event("down", 5, 0), ]
    assert assemble(events, 300 * MS)[0].final is False
    assert [(n.digits, n.final) for n in assemble(events, 700 * MS)] == [("5", False)]


def test_lost_release_counts_as_short_after_max_hold():
    events = [Event("down", 6, 0)]
    n = assemble(events, 6000 * MS)
    assert [(x.digits, x.final) for x in n] == [("6", True)]


def test_firmware_without_release_events_gives_single_digit_numbers():
    events = [Event("down", 2, 0), Event("down", 3, 400 * MS), Event("down", 4, 5000 * MS)]
    got = assemble(events, FAR)
    assert [(n.digits, n.ts_us // MS) for n in got] == [("3", 400), ("4", 5000)]   # "2","3" form a sequence ended by timeout


def test_events_in_any_arrival_order_give_the_same_result():
    events = ev([(1, 0, 100), (2, 300, 400), (3, 600, 1300)])
    assert assemble(list(reversed(events)), FAR) == assemble(events, FAR)


def test_up_without_down_is_ignored():
    assert assemble([Event("up", 1, 5)], FAR) == []


def test_latest_choice_skips_numbers_that_are_too_long_or_invalid():
    numbers = assemble(ev([(1, 0, 100), (2, 300, 400), (3, 600, 1300), (4, 5000, 5100)]), FAR)
    assert [n.digits for n in numbers] == ["123", "4"]
    assert latest_choice(numbers, 1).digits == "4"
    assert latest_choice(numbers, 3, valid=lambda d: d == "123").digits == "123"
    assert latest_choice(numbers, 1, valid=lambda d: False) is None
