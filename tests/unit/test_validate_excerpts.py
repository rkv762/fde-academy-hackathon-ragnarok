"""T048: quoted excerpts must be word-for-word from a chunk actually used; sources must be ones actually used."""
from lanesure.schemas import envelope
from lanesure.validate import check_excerpts, check_sources

CHUNK = {"text": "F1 A claim must be intimated\nwithin 48 hours of the loss, unless a circular allows longer."}


def test_verbatim_excerpt_kept():
    env = envelope('Answer. clause F1: "F1 A claim must be intimated within 48 hours of the loss" end', "48 hours", ["x"])
    out, f = check_excerpts(env, [CHUNK])
    assert f == [] and "within 48 hours" in out.answer


def test_reworded_excerpt_dropped():
    env = envelope('Answer. clause F1: "A claim should be reported inside two days of the accident" end', "48 hours", ["x"])
    out, f = check_excerpts(env, [CHUNK])
    assert f == ["EXCERPT_NOT_VERBATIM"] and "two days" not in out.answer and out.value == "48 hours"


def test_cut_excerpt_with_marker_is_checked_without_marker():
    env = envelope('clause F1: "F1 A claim must be intimated within 48 hours ..."', None, [])
    assert check_excerpts(env, [CHUNK])[1] == []


def test_unused_source_removed():
    env = envelope("a", None, ["used", "invented"])
    out, f = check_sources(env, ["used"])
    assert out.sources == ["used"] and f == ["SOURCE_NOT_USED"]
