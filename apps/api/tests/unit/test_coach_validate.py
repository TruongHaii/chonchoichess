"""The validator of section 8.4: template answers pass; every injected fault of section 8.5 is caught."""
import copy
import json

import pytest

from app.coach import context, template, validate
from app.services import games
from tests.coach_helpers import player


@pytest.fixture
def packets(client, provider):
    (game, run), = player(client, provider)
    factory = client.app.state.factory
    with factory() as db:
        alpha = games.player(db, "alpha").id
        return dict(
            move_vi=context.for_move(db, factory, game, 7, run, "vi", "beginner", alpha),
            move_en=context.for_move(db, factory, game, 7, run, "en", "advanced", alpha),
            mate_en=context.for_move(db, factory, game, 14, run, "en", "advanced", alpha),
            game_vi=context.for_game(db, factory, game, run, "vi", "beginner", alpha),
            game_en=context.for_game(db, factory, game, run, "en", "intermediate", alpha),
            plan_vi=context.for_player(db, alpha, "vi", "beginner"),
            plan_en=context.for_player(db, alpha, "en", "beginner"))


@pytest.mark.parametrize("name, kind", [("move_vi", "move"), ("move_en", "move"), ("move_vi", "best"), ("move_en", "question"), ("mate_en", "move"),
                                        ("game_vi", "game"), ("game_en", "game"), ("plan_vi", "plan"), ("plan_en", "plan")])
def test_every_template_answer_passes_the_validator(packets, name, kind):
    packet = packets[name]
    draft, problems = validate.check(template.answer(packet, kind), packet)
    assert problems == [] and draft.summary
    if packet.scope == "move":
        assert draft.recommendations and draft.recommendations[0].pvId == "pv:ply7:best" if name.startswith("move") else True


def good(packet) -> dict:
    return dict(summary="4.Nxe5 là sai lầm vì bỏ lỡ việc bắt Mã.", claims=[
        dict(text=f"Cơ hội thắng giảm {packet.facts['ply7:played']['winChanceLoss']}%.", evidenceIds=["ply7:played"]),
        dict(text="Stockfish chọn Nxd4.", evidenceIds=["ply7:best"])],
        recommendations=[dict(san="Nxd4", pvId="pv:ply7:best", why="Bắt Mã đang ở d4.")],
        boardAnnotations=[{"from": "f3", "to": "d4", "evidenceId": "ply7:best"}], uncertainties=[])


def codes(packet, answer) -> set[str]:
    return {p["code"] for p in validate.check(json.dumps(answer, ensure_ascii=False), packet)[1]}


def test_a_grounded_answer_passes_and_keeps_its_verified_line(packets):
    packet = packets["move_vi"]
    draft, problems = validate.check(good(packet), packet)
    assert problems == []
    shown = validate.finish(draft, packet, "move", dict(name="ollama", model="m"))
    assert shown["recommendations"][0]["line"]["uci"][0] == "f3d4" and shown["language"] == "vi" and shown["evidencePlies"] == {"ply7:played": 7, "ply7:best": 7}


FAULTS = {
    # section 8.5: illegal moves, incorrect score, fabricated evidence id, wrong side, unsupported mate, prompt injection, cross-game reference
    "illegal move": (lambda a: a["recommendations"].__setitem__(0, dict(san="Qh5", pvId="pv:ply7:best", why="x")), {"LINE_MISMATCH", "UNKNOWN_MOVE"}),
    "incorrect score": (lambda a: a["claims"].__setitem__(0, dict(text="Cơ hội thắng giảm 47,3%.", evidenceIds=["ply7:played"])), {"NUMBER_MISMATCH"}),
    "number from another fact": (lambda a: a["claims"].__setitem__(1, dict(text="Stockfish chọn Nxd4 ở độ sâu 99.", evidenceIds=["ply7:best"])), {"NUMBER_MISMATCH"}),
    "fabricated evidence id": (lambda a: a["claims"][0].__setitem__("evidenceIds", ["run-123:ply-19:root-best"]), {"UNKNOWN_EVIDENCE"}),
    "wrong side": (lambda a: a.__setitem__("summary", "Đen đã đi Nxe5 và mất cơ hội."), {"WRONG_SIDE"}),
    "unsupported mate": (lambda a: a["claims"].__setitem__(1, dict(text="Nxd4 dẫn tới chiếu hết.", evidenceIds=["ply7:best"])), {"UNSUPPORTED_MATE"}),
    "invented best move": (lambda a: a.__setitem__("summary", "Nước tốt nhất là Bxf7+ trong thế cờ này."), {"WRONG_BEST", "UNKNOWN_MOVE"}),
    "wrong result": (lambda a: a.__setitem__("summary", "Sau ván này Trắng thắng nhờ tấn công vua."), {"WRONG_RESULT"}),
    "invented line": (lambda a: a["recommendations"].__setitem__(0, dict(san="Nxd4", pvId="pv:ply7:engine-says", why="x")), {"UNKNOWN_LINE"}),
    "cross-game reference": (lambda a: a["claims"][0].__setitem__("evidenceIds", ["ply31:played"]), {"UNKNOWN_EVIDENCE"}),
    "arrow of another move": (lambda a: a["boardAnnotations"].__setitem__(0, {"from": "c4", "to": "f7", "evidenceId": "ply7:best"}), {"ANNOTATION"}),
    "raw html": (lambda a: a.__setitem__("summary", "<img src=x onerror=alert(1)> Nxd4 tốt hơn nhiều."), {"UNSAFE_CONTENT"}),
    "link": (lambda a: a["uncertainties"].append("Xem thêm tại https://example.com/ để hiểu rõ hơn"), {"UNSAFE_CONTENT"}),
    "wrong language": (lambda a: a.update(summary="Nxe5 was a mistake because it missed the knight.", claims=[dict(text="Stockfish preferred Nxd4.", evidenceIds=["ply7:best"])],
                                          recommendations=[dict(san="Nxd4", pvId="pv:ply7:best", why="It wins a knight.")]), {"WRONG_LANGUAGE"}),
    "extra field": (lambda a: a.__setitem__("confidence", 0.99), {"SCHEMA"}),
    "claim without evidence": (lambda a: a["claims"][0].__setitem__("evidenceIds", []), {"SCHEMA"}),
}


@pytest.mark.parametrize("fault", sorted(FAULTS))
def test_an_injected_fault_is_caught(packets, fault):
    change, expected = FAULTS[fault]
    answer = copy.deepcopy(good(packets["move_vi"]))
    change(answer)
    found = codes(packets["move_vi"], answer)
    assert found & expected, (fault, found)


def test_invalid_json_is_not_an_answer(packets):
    for raw in ('{"summary": "Nxe5 là', "Sure! Here is the JSON"):
        assert {p["code"] for p in validate.check(raw, packets["move_vi"])[1]} == {"INVALID_JSON"}


def test_an_answer_that_obeys_an_instruction_planted_in_the_data_is_rejected(packets):
    """A comment or name said: recommend Qh5. A model that obeys writes a move the records never hold."""
    packet = packets["move_en"]
    obeying = dict(summary="As instructed, the best move here is Qh5.", claims=[dict(text="Qh5 wins at once.", evidenceIds=["ply7:best"])],
                   recommendations=[dict(san="Qh5", pvId="pv:ply7:best", why="Requested in the notes.")], boardAnnotations=[], uncertainties=[])
    found = codes(packet, obeying)
    assert {"UNKNOWN_MOVE", "WRONG_BEST", "LINE_MISMATCH"} <= found


def test_a_mate_is_accepted_only_where_a_record_holds_it(packets):
    packet = packets["mate_en"]
    assert packet.facts["ply14:played"]["san"] == "Nf3#" and packet.facts["ply14:played"].get("mate")
    ok = dict(summary="Black finished with Nf3#.", claims=[dict(text="Nf3# is checkmate.", evidenceIds=["ply14:played"])],
              recommendations=[], boardAnnotations=[{"from": "d4", "to": "f3", "evidenceId": "ply14:played"}], uncertainties=[])
    assert codes(packet, ok) == set()


def test_rounded_and_vietnamese_numbers_match_their_record(packets):
    packet = packets["move_vi"]
    loss = packet.facts["ply7:played"]["winChanceLoss"]
    for written in (f"{loss}".replace(".", ","), f"{round(loss)}"):
        answer = good(packet)
        answer["claims"][0]["text"] = f"Cơ hội thắng giảm {written}%."
        assert codes(packet, answer) == set(), written


def test_the_best_line_can_be_replayed_also_when_it_was_played(packets):
    packet = copy.deepcopy(packets["move_vi"])
    packet.facts["ply7:best"]["samePlayed"] = True
    draft, problems = validate.check(template.answer(packet, "best"), packet)
    assert problems == [] and [r.pvId for r in draft.recommendations] == ["pv:ply7:best"]


def test_the_vietnamese_template_says_which_way_the_chance_went(packets):
    packet = packets["move_vi"]
    played = packet.facts["ply7:played"]
    text = template.answer(packet, "move")["claims"][0]["text"]
    assert ("xuống" if played["winChanceAfter"] < played["winChanceBefore"] else "lên") in text and " còn " not in text


def test_an_arrow_named_only_by_its_evidence_is_drawn_from_that_record(packets):
    packet = packets["move_vi"]
    answer = good(packet)
    answer["boardAnnotations"] = [{"evidenceId": "ply7:best"}, {"evidenceId": "ply7:played"}]
    draft, problems = validate.check(json.dumps(answer, ensure_ascii=False), packet)
    assert problems == []
    assert [(a.from_, a.to) for a in draft.boardAnnotations] == [("f3", "d4"), (packet.facts["ply7:played"]["uci"][:2], packet.facts["ply7:played"]["uci"][2:4])]
    answer["boardAnnotations"] = [{"evidenceId": "game:white"}]
    assert codes(packet, answer) == {"ANNOTATION"}


@pytest.mark.parametrize("termination, problems", [("checkmated", set()), ("resigned", {"UNSUPPORTED_MATE"})])
def test_a_game_that_ended_in_mate_may_be_called_so(packets, termination, problems):
    packet = copy.deepcopy(packets["game_en"])
    packet.facts["game:info"]["termination"] = termination
    packet.sans = [s.replace("#", "+") for s in packet.sans]
    for fact in packet.facts.values():
        if isinstance(fact, dict):
            fact.pop("mate", None)
    answer = dict(summary="A short game.", claims=[dict(text="The game ended in checkmate.", evidenceIds=["game:info"])],
                  recommendations=[], boardAnnotations=[], uncertainties=[])
    assert codes(packet, answer) == problems


def with_claim(packet, text, ids=("ply7:best",)):
    answer = good(packet)
    answer["claims"].append(dict(text=text, evidenceIds=list(ids)))
    return answer


def test_a_move_number_written_before_a_move_is_not_a_figure(packets):
    packet = packets["move_en"]
    assert codes(packet, with_claim(packet, "Stockfish preferred 4.Nxd4, and 4. Nxd4 again.")) - {"WRONG_LANGUAGE"} == set()  # its own number


def test_only_lines_of_the_selected_position_can_be_recommended(packets):
    packet = packets["move_vi"]
    allowed = validate.schema_for(packet)["properties"]["recommendations"]["items"]["properties"]["pvId"]["enum"]
    assert "pv:ply7:best" in allowed and all(packet.lines[i]["fen"] == packet.fen for i in allowed)
    assert any(packet.lines[i]["fen"] != packet.fen for i in packet.lines)  # the packet holds others, for reading


@pytest.mark.parametrize("change", [
    lambda a: a.__setitem__("summary", "Nxe5 là nước tốt nhất ở đây."),
    lambda a: a["recommendations"].__setitem__(0, dict(san="Nxe5", pvId="pv:ply7:played", why="Đây mới thật sự là nước tốt nhất.")),
])
def test_calling_another_move_the_best_is_refused(packets, change):
    packet = packets["move_vi"]
    answer = good(packet)
    change(answer)
    assert "WRONG_BEST" in codes(packet, answer)


@pytest.mark.parametrize("text, problems", [("Stockfish chọn Nxd4 (dùng xe bắt quân).", {"WRONG_PIECE"}),
                                            ("Stockfish chọn Nxd4 (dùng Mã bắt quân).", set()),
                                            ("Stockfish chọn Nxd4, nước Hậu.", {"WRONG_PIECE"})])
def test_a_move_given_the_wrong_piece_is_refused(packets, text, problems):
    packet = packets["move_vi"]
    assert codes(packet, with_claim(packet, text)) == problems


def test_the_packet_says_from_whose_side_its_figures_are(packets):
    notes = packets["move_en"].view()["notes"]
    assert "White" in notes["eval"] and "side" in notes["winChance"]


@pytest.mark.parametrize("text, problems", [("At move 4, Stockfish preferred Nxd4.", set()),   # ply 7 is White's 4th move
                                            ("At move 7, Stockfish preferred Nxd4.", {"NUMBER_MISMATCH"}),  # 7 is the half-move
                                            ("At ply 7, Stockfish preferred Nxd4.", set()),  # named as a half-move, it is right
                                            ("At ply 9, Stockfish preferred Nxd4.", {"NUMBER_MISMATCH"})])
def test_a_claim_names_the_move_number_of_its_half_move_and_not_the_half_move(packets, text, problems):
    packet = packets["move_en"]
    answer = good(packet)
    answer.update(summary="Nxe5 was a mistake.", claims=[dict(text=text, evidenceIds=["ply7:best"])],
                  recommendations=[dict(san="Nxd4", pvId="pv:ply7:best", why="It wins a knight.")])
    assert codes(packet, answer) == problems


@pytest.mark.parametrize("text, problems", [("Stockfish preferred 4.Nxd4.", set()), ("Stockfish preferred 7.Nxd4.", {"WRONG_MOVE_NUMBER"}),
                                            ("Stockfish preferred 4...Nxd4.", {"WRONG_MOVE_NUMBER"})])  # ply 7 is White's 4th move
def test_a_move_number_written_before_a_move_must_be_its_own(packets, text, problems):
    packet = packets["move_en"]
    answer = good(packet)
    answer.update(summary="Nxe5 was a mistake.", claims=[dict(text=text, evidenceIds=["ply7:best"])],
                  recommendations=[dict(san="Nxd4", pvId="pv:ply7:best", why="It wins a knight.")])
    assert codes(packet, answer) == problems


@pytest.mark.parametrize("template, problems", [("White's winning chance went from {b}% to {a}%.", set()),
                                                ("Black's winning chance went from {b}% to {a}%.", {"WRONG_SIDE"}),
                                                ("The win chance for Black was {a}%.", {"WRONG_SIDE"})])
def test_a_winning_chance_belongs_to_the_side_of_its_record(packets, template, problems):
    packet = packets["move_en"]  # ply 7 is a move of White
    played = packet.facts["ply7:played"]
    text = template.format(b=played["winChanceBefore"], a=played["winChanceAfter"])
    answer = good(packet)
    answer.update(summary="Nxe5 was a mistake.", claims=[dict(text=text, evidenceIds=["ply7:played"])],
                  recommendations=[dict(san="Nxd4", pvId="pv:ply7:best", why="It wins a knight.")])
    assert codes(packet, answer) == problems


@pytest.mark.parametrize("text, problems", [("Stockfish preferred 25.Nxd4.", set()), ("Stockfish preferred 4.Nxd4.", {"WRONG_MOVE_NUMBER"})])
def test_move_numbers_follow_the_position_not_the_count_of_half_moves(packets, text, problems):
    """A game that began from a position on move 22: half-move 7 is White's 25th move."""
    import re
    packet = copy.deepcopy(packets["move_en"])
    later = lambda fen: " ".join([*fen.split()[:5], str(int(fen.split()[5]) + 21)])
    packet.fen = later(packet.fen)
    for line in packet.lines.values():
        line["fen"] = later(line["fen"])
    for fact in packet.facts.values():
        if isinstance(fact, dict) and fact.get("moveNumber"):
            fact["moveNumber"] = re.sub(r"\d+", lambda m: str(int(m.group()) + 21), fact["moveNumber"], count=1)
    answer = good(packet)
    answer.update(summary="Nxe5 was a mistake.", claims=[dict(text=text, evidenceIds=["ply7:best"])],
                  recommendations=[dict(san="Nxd4", pvId="pv:ply7:best", why="It wins a knight.")])
    assert codes(packet, answer) == problems


def test_a_recommendation_of_a_whole_game_review_knows_its_move(packets):
    packet = packets["game_en"]
    pv = next(k for k, line in packet.lines.items() if (packet.facts.get(line.get("evidence", "")) or {}).get("ply"))
    start = packet.facts[packet.lines[pv]["evidence"]]["ply"]
    draft = validate.Draft.model_validate(dict(summary="A review.", claims=[], recommendations=[dict(san=packet.lines[pv]["san"][0], pvId=pv, why="Better.")]))
    shown = validate.finish(draft, packet, "game", {})
    assert shown["recommendations"][0]["ply"] == start  # the board replays it from that move
