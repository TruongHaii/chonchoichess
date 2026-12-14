"""Checks a coach answer against its evidence packet (section 8.4). Each problem has a code; no problem means valid.

The checks are deterministic and cannot prove prose right. They hold every concrete thing to the records: ids, moves,
lines, numbers, mates, sides, results and the language. What they cannot check is labelled interpretation by the
prompt and sampled by people (docs/analysis/coach.md).
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any, Literal

import chess
from pydantic import BaseModel, ConfigDict, Field, ValidationError

SQUARE = r"[a-h][1-8]"
# A move written in algebraic notation with a piece, a capture or castling. A bare square such as e4 is not taken for a move.
SAN = r"(?:O-O(?:-O)?|0-0(?:-0)?|[KQRBN][a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?|[a-h]x[a-h][1-8](?:=[QRBN])?)[+#]?"
ANY_SAN = r"(?:" + SAN + r"|[a-h][1-8](?:=[QRBN])?[+#]?)"  # also a pawn push, where the sentence says it is a move
MOVE = re.compile(r"(?<![\w/])" + SAN + r"(?![\w])")
NUMBER = re.compile(r"(?<![\w.])[-+−]?\d+(?:[.,]\d+)?(?![\w])")
MATE = re.compile(r"\b(?:checkmate|mate|mates|mating)\b|chiếu hết|chiếu bí|chiếu mat|(?<![\w])M[+-]?\d", re.IGNORECASE)
UNSAFE = re.compile(r"<\s*/?\s*[a-zA-Z][^>]*>|https?://|javascript:|```", re.IGNORECASE)
BEST = re.compile(r"(?:best move(?: here)?(?: was| is| would be)?|nước (?:đi )?tốt nhất(?: ở đây)?(?: là| sẽ là)?)\s*:?\s*\**\s*(?P<san>" + ANY_SAN + r")(?![\w])", re.IGNORECASE)
WON = re.compile(r"\b(White|Black) (?:won|wins|win)\b|\b(Trắng|Đen) (?:đã )?thắng\b", re.IGNORECASE)
PLAYED = re.compile(r"\b(White|Black|Trắng|Đen) (?:played|plays|đi|đã đi|chơi|đã chơi)\s+\**(?P<san>" + ANY_SAN + r")(?![\w])", re.IGNORECASE)
# "X was the best move", "X là nước tốt nhất": the same claim with the move first.
BEST_AFTER = re.compile(r"(?<![\w/])(?P<san>" + ANY_SAN + r")(?![\w])[^.;\n]{0,20}?\b(?:(?:was|is|would be) (?:the |a )?(?:actual |real |truly )?best\b|"
                        r"(?:mới )?(?:thật sự )?là nước (?:đi )?tốt nhất)", re.IGNORECASE)
BEST_WORD = re.compile(r"\bthe (?:actual |real )?best\b(?! (?:chance|chances|reply|answer|defen[cs]e))|nước (?:đi )?tốt nhất", re.IGNORECASE)
# A piece named for a move right after it: "Nd5 (đi xe đến…)", "Nxd4, nước Hậu", "Nf3 (the rook moves…)".
PIECE_WORDS = {"xe": "R", "mã": "N", "tượng": "B", "hậu": "Q", "vua": "K", "quân tốt": "P", "con tốt": "P",
               "rook": "R", "knight": "N", "bishop": "B", "queen": "Q", "king": "K", "pawn": "P"}
PIECE = re.compile(r"(?<![\w])(" + "|".join(sorted(PIECE_WORDS, key=len, reverse=True)) + r")(?![\w])", re.IGNORECASE)
TARGET = re.compile(r"(?:bắt|ăn|tấn công|đổi|chiếu|ghim|đe dọa|dọa|takes|take|captures|capture|attacks|attack|wins|win|trades|trade|pins|pin|forks|fork|"
                    r"threatens|threaten|checks|check|against|on|of|the opponent's|black's|white's)\s+(?:the\s+|a\s+|quân\s+|con\s+)?$", re.IGNORECASE)
AFTER_MOVE = re.compile(r"^\s*(?:\(([^)]{0,50})\)|,\s*([^,.;()]{0,30}))")
# "25.Nf3" or "25...Nf6": the number and the dots must be those of that move in the records.
NUMBERED = re.compile(r"(?<![\w.])(\d+)\s*(\.\.\.|…|\.)\s*(?P<san>" + ANY_SAN + r")(?![\w])")
# Whose winning chance a sentence speaks of.
CHANCE_OF = re.compile(r"\b(White|Black)'s win(?:ning)? chances?|\bwin(?:ning)? chances? (?:for|of) (White|Black)\b|cơ hội thắng (?:của|cho) (Trắng|Đen)", re.IGNORECASE)
VIETNAMESE = re.compile(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹáàãéèíìóòõúùýĂÂĐÊÔƠƯ]")
SIDES = {"white": "white", "black": "black", "trắng": "white", "đen": "black"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Claim(Strict):
    text: str = Field(min_length=1, max_length=600)
    evidenceIds: list[str] = Field(min_length=1, max_length=6)


class Recommendation(Strict):
    san: str = Field(min_length=2, max_length=10)
    uci: str | None = Field(default=None, max_length=5)
    pvId: str = Field(max_length=60)
    why: str = Field(max_length=600)


class Annotation(Strict):
    from_: str | None = Field(default=None, alias="from", pattern=f"^{SQUARE}$")  # empty: drawn from the record
    to: str | None = Field(default=None, pattern=f"^{SQUARE}$")
    evidenceId: str = Field(max_length=60)


class Draft(Strict):
    """What the model writes. Language, scope and provider are added by the server, never taken from the model."""
    summary: str = Field(min_length=1, max_length=1500)
    claims: list[Claim] = Field(default_factory=list, max_length=8)
    recommendations: list[Recommendation] = Field(default_factory=list, max_length=3)
    boardAnnotations: list[Annotation] = Field(default_factory=list, max_length=6)
    uncertainties: list[str] = Field(default_factory=list, max_length=5)


SCHEMA: dict = {  # given to the model as its output format; the same shape as Draft
    "type": "object", "additionalProperties": False, "required": ["summary", "claims"],  # the rest may be left out, so a model can end
    "properties": {
        "summary": {"type": "string"},
        "claims": {"type": "array", "maxItems": 8, "items": {"type": "object", "additionalProperties": False, "required": ["text", "evidenceIds"],
                   "properties": {"text": {"type": "string"}, "evidenceIds": {"type": "array", "minItems": 1, "maxItems": 6, "items": {"type": "string"}}}}},
        "recommendations": {"type": "array", "maxItems": 3, "items": {"type": "object", "additionalProperties": False, "required": ["san", "pvId", "why"],
                            "properties": {"san": {"type": "string"}, "pvId": {"type": "string"}, "why": {"type": "string"}}}},
        "boardAnnotations": {"type": "array", "maxItems": 6, "items": {"type": "object", "additionalProperties": False, "required": ["from", "to", "evidenceId"],
                             "properties": {"from": {"type": "string"}, "to": {"type": "string"}, "evidenceId": {"type": "string"}}}},
        "uncertainties": {"type": "array", "maxItems": 5, "items": {"type": "string"}}}}


def schema_for(packet) -> dict:
    """The output format of one question: SCHEMA with this packet's evidence ids and verified lines as the only choices,
    and board arrows named by their record only. The model then cannot write an id of another game or guess a square;
    every answer is still checked by check()."""
    out = copy.deepcopy(SCHEMA)
    props = out["properties"]
    facts = sorted(packet.facts)
    props["claims"]["items"]["properties"]["evidenceIds"]["items"]["enum"] = facts
    recs = props["recommendations"]
    here = sorted(k for k, v in packet.lines.items() if not (packet.scope == "move" and packet.fen) or v["fen"] == packet.fen)
    if here:  # a move answer recommends only lines of the selected position
        recs["items"]["properties"]["pvId"]["enum"] = here
    else:
        recs["maxItems"] = 0
    # The model names the record of a move; the server draws that move's squares, so no square is ever guessed.
    moving = sorted(k for k, v in packet.facts.items() if isinstance(v, dict) and v.get("uci")) + sorted(packet.lines)
    props["boardAnnotations"] = {"type": "array", "maxItems": 6 if moving else 0, "items": {
        "type": "object", "additionalProperties": False, "required": ["evidenceId"], "properties": {"evidenceId": {"type": "string", "enum": moving or ["-"]}}}}
    return out


def _bare(san: str) -> str:
    return san.replace("0-0-0", "O-O-O").replace("0-0", "O-O").rstrip("+#")


def _numbers(value: Any) -> set[float]:
    """Every number in a fact, also those written in text such as +0.58, M-3 or 25... ."""
    out: set[float] = set()
    if isinstance(value, bool) or value is None:
        return out
    if isinstance(value, (int, float)):
        out |= {float(value), abs(float(value)), round(float(value), 1), round(abs(float(value)), 1)}
    elif isinstance(value, str):
        for m in NUMBER.finditer(MOVE.sub(" ", value).replace("M", " ")):
            n = float(m.group().replace(",", ".").replace("−", "-"))
            out |= {n, abs(n), round(n, 1), round(abs(n), 1)}
    elif isinstance(value, dict):
        for k, v in value.items():
            if k != "ply":  # a half-move count is not a figure for prose; its move number is (see _moves)
                out |= _numbers(v)
    elif isinstance(value, (list, tuple, set)):
        for v in value:
            out |= _numbers(v)
    return out


def _moves(ids) -> set[float]:
    """The move numbers of the half-moves these ids are about: ply 26 is move 13."""
    return {float((int(m.group(1)) + 1) // 2) for m in (re.match(r"(?:pv:)?ply(\d+):", i) for i in ids) if m}


HALF_MOVE = re.compile(r"(?<![\w])(?:ply|half-move|nửa nước)\s+(\d+)(?!\w|[.,]\d)", re.IGNORECASE)


def _named_plies(text: str, ids) -> str:
    """The text without "ply 26" where half-move 26 is one these ids are about: a half-move named as such is right."""
    plies = {m.group(1) for m in (re.match(r"(?:pv:)?ply(\d+):", i) for i in ids) if m}
    return HALF_MOVE.sub(lambda m: " " if m.group(1) in plies else m.group(), text)


def _written(text: str) -> list[float]:
    """Numbers a reader sees in prose, with moves and squares taken out first so that Nf3 or e4 are not numbers."""
    clean = re.sub(r"(?<![\w.])\d+\s*\.{1,3}\s*(?=" + ANY_SAN + r")", " ", text)  # 13...hxg6, 27.Nxd4: move numbers
    clean = MOVE.sub(" ", clean)
    clean = re.sub(r"(?<![\w])[a-h][1-8](?![\w])", " ", clean)
    clean = re.sub(r"(?<=\d)\.{1,3}(?!\d)", " ", clean)  # 25. and 25... are move numbers
    out = []
    for m in NUMBER.finditer(clean):
        text_ = m.group().replace("−", "-")
        # 12,5 is Vietnamese for 12.5; 1,200 does not occur in these records
        out.append(abs(float(text_.replace(",", "."))))
    return out


def _matches(n: float, allowed: set[float]) -> bool:
    """The same value, or the same value rounded to a whole number (44.7 written as 45)."""
    whole = n == round(n)
    return any(abs(n - a) <= 0.051 or (whole and abs(n - a) <= 0.5) for a in allowed)


def check(raw: str | dict, packet) -> tuple[Draft | None, list[dict]]:
    """The parsed answer and its problems. An answer with problems is never shown as valid."""
    problems: list[dict] = []
    add = lambda code, detail="": problems.append(dict(code=code, detail=str(detail)[:200]))
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError) as error:
        add("INVALID_JSON", error)
        return None, problems
    try:
        draft = Draft.model_validate(data)
    except ValidationError as error:
        add("SCHEMA", "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()[:4]))
        return None, problems
    texts = [draft.summary, *(c.text for c in draft.claims), *(r.why for r in draft.recommendations), *draft.uncertainties]
    everything = " ".join(texts)
    facts, lines = packet.facts, packet.lines
    if UNSAFE.search(everything):
        add("UNSAFE_CONTENT", UNSAFE.search(everything).group())
    # Language: Vietnamese answers carry Vietnamese letters, English ones do not.
    letters = len(VIETNAMESE.findall(everything))
    if packet.language == "vi" and letters < max(3, len(everything) // 80):
        add("WRONG_LANGUAGE", "vi")
    if packet.language == "en" and letters > max(2, len(everything) // 200):
        add("WRONG_LANGUAGE", "en")
    known = set(facts) | set(lines)
    for claim in draft.claims:
        for ref in claim.evidenceIds:
            if ref not in known:
                add("UNKNOWN_EVIDENCE", ref)
    for a in draft.boardAnnotations:
        if a.evidenceId not in known:
            add("UNKNOWN_EVIDENCE", a.evidenceId)
    sans = {_bare(s) for s in packet.sans if s}
    for text in texts:
        for m in MOVE.finditer(text):
            if _bare(m.group()) not in sans:
                add("UNKNOWN_MOVE", m.group())
    for r in draft.recommendations:
        line = lines.get(r.pvId)
        if line is None:
            add("UNKNOWN_LINE", r.pvId)
            continue
        if _bare(r.san) != _bare(line["san"][0]):
            add("LINE_MISMATCH", f"{r.san} is not the first move of {r.pvId} ({line['san'][0]})")
        if r.uci and r.uci != line["uci"][0]:
            add("LINE_MISMATCH", f"{r.uci} is not {line['uci'][0]}")
        board = chess.Board(line["fen"])
        try:
            board.parse_san(r.san)
        except ValueError:
            add("ILLEGAL_MOVE", r.san)
        if packet.fen and line["fen"] != packet.fen:
            add("WRONG_POSITION", r.pvId)
    for a in draft.boardAnnotations:
        if a.from_ is None:  # named only by its record: draw the move of that record
            fact = facts.get(a.evidenceId) or {}
            move = fact.get("uci") or ((lines.get(a.evidenceId) or lines.get(fact.get("pvId", "")) or {}).get("uci") or [""])[0]
            if len(move) < 4:
                add("ANNOTATION", f"{a.evidenceId} holds no move")
                continue
            a.from_, a.to = move[:2], move[2:4]
        if a.to is None:
            continue
        uci = a.from_ + a.to
        source = lines.get(a.evidenceId) or lines.get((facts.get(a.evidenceId) or {}).get("pvId", ""))
        moves = {u[:4] for u in (source or {}).get("uci", [])[:1]} | {(facts.get(a.evidenceId) or {}).get("uci", "")[:4]}
        if uci not in moves:
            add("ANNOTATION", f"{uci} is not the move of {a.evidenceId}")
    # Move numbers written before a move are those of that move, read from the position where the records hold it:
    # a game from a set-up position can start on any move and with either side.
    start_of: dict[int, tuple[int, bool]] = {}
    for line in lines.values():
        ply = (facts.get(line.get("evidence", "")) or {}).get("ply")
        if ply and line.get("fen"):
            start_of[ply] = _numbering(line["fen"])
    known: dict[str, set[tuple[int, bool]]] = {}
    for f in facts.values():
        if isinstance(f, dict) and f.get("san") and f.get("ply"):
            at = start_of.get(f["ply"]) or _label(f.get("moveNumber")) or ((f["ply"] + 1) // 2, f["ply"] % 2 == 1)
            known.setdefault(_bare(f["san"]), set()).add(at)
    for line in lines.values():
        at = _numbering(line["fen"]) if line.get("fen") else None
        for san in line["san"] if at else []:
            known.setdefault(_bare(san), set()).add(at)
            at = (at[0], False) if at[1] else (at[0] + 1, True)
    for text in texts:
        for m in NUMBERED.finditer(text):
            places = known.get(_bare(m.group("san")))
            if places and (int(m.group(1)), m.group(2) == ".") not in places:
                add("WRONG_MOVE_NUMBER", m.group())
    # A winning chance is that of the side that made the move of its record.
    for claim in draft.claims:
        said = CHANCE_OF.search(claim.text)
        if not said:
            continue
        side = SIDES[next(g for g in said.groups() if g).lower()]
        chances = {s: set() for s in ("white", "black")}
        for ref in claim.evidenceIds:
            f = facts.get(ref) or {}
            if f.get("side") in chances:
                chances[f["side"]] |= _numbers({k: v for k, v in f.items() if k.startswith("winChance") and k != "winChanceLoss"})
        written = _written(_named_plies(claim.text, claim.evidenceIds))
        other = chances["black" if side == "white" else "white"]
        if any(_matches(n, other) and not _matches(n, chances[side]) for n in written):
            add("WRONG_SIDE", claim.text[:80])
    # Numbers: a claim's numbers must be in the facts it cites; other prose may use any number of the packet.
    everywhere = _numbers(facts) | _numbers({k: v["san"] for k, v in lines.items()}) | _moves(facts)
    for claim in draft.claims:
        cited = _numbers([facts.get(ref) or {"san": (lines.get(ref) or {}).get("san")} for ref in claim.evidenceIds]) | _moves(claim.evidenceIds)
        for n in _written(_named_plies(claim.text, claim.evidenceIds)):
            if not _matches(n, cited):
                add("NUMBER_MISMATCH", f"{n} in: {claim.text[:80]}")
    for text in [draft.summary, *(r.why for r in draft.recommendations), *draft.uncertainties]:
        for n in _written(_named_plies(text, facts)):
            if not _matches(n, everywhere):
                add("NUMBER_MISMATCH", f"{n} in: {text[:80]}")
    # Mate only when a record holds one.
    ended = lambda f: "checkmate" in str(f.get("termination", "")).lower()  # the game itself ended in mate
    mate_known = any(isinstance(f, dict) and (f.get("mate") or ended(f)) for f in facts.values()) or any("#" in s for s in packet.sans)
    for claim in draft.claims:
        if MATE.search(claim.text):
            cited = [facts.get(ref, {}) for ref in claim.evidenceIds]
            if not any(f.get("mate") or ended(f) or "#" in str(f.get("san", "")) or "#" in str(f.get("opponentBestReply", "")) for f in cited) and \
                    not any("#" in s for ref in claim.evidenceIds for s in (lines.get(ref) or {}).get("san", [])):
                add("UNSUPPORTED_MATE", claim.text[:80])
    for text in [draft.summary, *(r.why for r in draft.recommendations)]:
        if MATE.search(text) and not mate_known:
            add("UNSUPPORTED_MATE", text[:80])
    # The best move, the side that played a move and the result must be the recorded ones.
    bests = {_bare(f["san"]) for k, f in facts.items() if k.endswith(":best") and f.get("san")}
    for text in texts:
        for m in [*BEST.finditer(text), *BEST_AFTER.finditer(text)]:
            if bests and _bare(m.group("san")) not in bests:
                add("WRONG_BEST", m.group("san"))
        for m in MOVE.finditer(text):
            after = AFTER_MOVE.match(text[m.end():])
            word = PIECE.search(after.group(1) or after.group(2)) if after else None
            if word and not TARGET.search((after.group(1) or after.group(2))[:word.start()]):
                san = m.group().lstrip()
                piece = "K" if san.startswith(("O-O", "0-0")) else san[0] if san[0] in "KQRBN" else "P"
                if PIECE_WORDS[word.group(1).lower()] != piece:
                    add("WRONG_PIECE", f"{san}: {word.group(1)}")
        for m in PLAYED.finditer(text):
            side = SIDES[m.group(1).lower()]
            by_side = {_bare(f["san"]) for k, f in facts.items() if k.endswith(":played") and f.get("side") == side}
            other = {_bare(f["san"]) for k, f in facts.items() if k.endswith(":played") and f.get("side") != side}
            if _bare(m.group("san")) in other and _bare(m.group("san")) not in by_side:
                add("WRONG_SIDE", m.group())
    for r in draft.recommendations:  # "this is the best move" said of a move that is not the best of its position
        source = (lines.get(r.pvId) or {}).get("evidence", "")
        best = (facts.get(source.split(":")[0] + ":best") or {}).get("san") if source else None
        if best and BEST_WORD.search(r.why) and _bare(r.san) != _bare(best):
            add("WRONG_BEST", f"{r.san}: {r.why[:60]}")
    result = (facts.get("game:info") or {}).get("result")
    winner = {"1-0": "white", "0-1": "black"}.get(result or "")
    for text in texts:
        for m in WON.finditer(text):
            said = SIDES[(m.group(1) or m.group(2)).lower()]
            if result and said != winner:
                add("WRONG_RESULT", m.group())
    if packet.scope in ("move", "game") and draft.claims and not any(ref in facts for c in draft.claims for ref in c.evidenceIds):
        add("NO_EVIDENCE", "no claim cites a fact")
    return draft, problems


def _numbering(fen: str) -> tuple[int, bool]:
    """Move number and whether White is to move, from the last two fields of a FEN."""
    parts = fen.split()
    return int(parts[5]), parts[1] == "w"


def _label(text) -> tuple[int, bool] | None:
    match = re.fullmatch(r"(\d+)(\.\.\.|…|\.)", str(text or ""))
    return (int(match[1]), match[2] == ".") if match else None


def finish(draft: Draft, packet, kind: str, provider: dict) -> dict:
    """The answer as stored and shown: the model's draft plus what the server knows about it."""
    recommendations = []
    for r in draft.recommendations:
        line = packet.lines[r.pvId]
        # The half-move it replaces, so a whole-game answer can replay it from its own position.
        ply = (packet.facts.get(line.get("evidence", "")) or {}).get("ply")
        recommendations.append(dict(san=line["san"][0], uci=line["uci"][0], pvId=r.pvId, why=r.why, ply=ply, line=dict(fen=line["fen"], uci=line["uci"], san=line["san"])))
    plies = {ref: packet.facts[ref].get("ply") for c in draft.claims for ref in c.evidenceIds if ref in packet.facts}
    return dict(language=packet.language, scope=packet.scope, kind=kind, summary=draft.summary,
                claims=[dict(text=c.text, evidenceIds=c.evidenceIds) for c in draft.claims], recommendations=recommendations,
                boardAnnotations=[dict(**{"from": a.from_}, to=a.to, evidenceId=a.evidenceId) for a in draft.boardAnnotations],
                practice=None, uncertainties=draft.uncertainties, provider=provider, evidencePlies={k: v for k, v in plies.items() if v})
