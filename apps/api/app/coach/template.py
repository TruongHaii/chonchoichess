"""The deterministic coach: fixed sentences filled from the evidence packet, in Vietnamese or English.

It is what the coach says with no model, after a timeout, or when a model's answer fails validation twice. It passes the
same validator as any model answer. It says plainly that it is a template, and it never answers a free question
beyond the records it has.
"""
from __future__ import annotations

from .context import WEAKNESS_FIGURE

CLASS = {
    "vi": {"brilliant": "nước xuất sắc", "great": "nước rất hay", "best": "nước tốt nhất", "excellent": "nước rất tốt", "good": "nước tốt",
           "book": "nước khai cuộc", "inaccuracy": "nước chưa chính xác", "mistake": "sai lầm", "miss": "bỏ lỡ cơ hội", "blunder": "sai lầm nghiêm trọng", "forced": "nước bắt buộc"},
    "en": {"brilliant": "a brilliant move", "great": "a great move", "best": "the best move", "excellent": "an excellent move", "good": "a good move",
           "book": "a book move", "inaccuracy": "an inaccuracy", "mistake": "a mistake", "miss": "a missed chance", "blunder": "a blunder", "forced": "a forced move"},
}
SIDE = {"vi": {"white": "Trắng", "black": "Đen"}, "en": {"white": "White", "black": "Black"}}
MOTIF = {
    "vi": {"checkmate": "chiếu hết", "fork": "đòn đôi", "double-attack": "tấn công kép", "pin": "đòn ghim", "skewer": "đòn xiên", "discovered-attack": "tấn công mở",
           "hanging-piece": "ăn quân không được bảo vệ", "back-rank": "đòn hàng cuối", "sacrifice": "thí quân"},
    "en": {"checkmate": "checkmate", "fork": "a fork", "double-attack": "a double attack", "pin": "a pin", "skewer": "a skewer", "discovered-attack": "a discovered attack",
           "hanging-piece": "taking an undefended piece", "back-rank": "a back-rank threat", "sacrifice": "a sacrifice"},
}
PHASE = {"vi": {"opening": "khai cuộc", "middlegame": "trung cuộc", "endgame": "tàn cuộc"}, "en": {"opening": "opening", "middlegame": "middlegame", "endgame": "endgame"}}
WEAK = {
    "vi": {"phase": "Độ chính xác thấp nhất ở {detail}: {value}% qua {games} ván.", "blunders": "Trung bình {value} sai lầm nghiêm trọng mỗi ván qua {games} ván.",
           "motif": "Bỏ lỡ {detail} {value} lần trong {games} ván.", "clock": "{value} lỗi xảy ra khi đồng hồ còn dưới 30 giây, trong {games} ván."},
    "en": {"phase": "Lowest accuracy in the {detail}: {value}% over {games} games.", "blunders": "{value} blunders per game on average over {games} games.",
           "motif": "Missed {detail} {value} times in {games} games.", "clock": "{value} errors came with under 30 seconds on the clock, in {games} games."},
}
NOTE = {"vi": "Đây là lời giải thích theo mẫu cố định, không phải AI.", "en": "This is a fixed template explanation, not AI."}


def _pct(value) -> str:
    return f"{value}%"


def _mover(lang: str, side: str) -> str:
    return SIDE[lang][side]


def _motifs(lang: str, names: list[str] | None) -> str:
    return ", ".join(MOTIF[lang].get(n, n) for n in names or [])


def _move(packet, key: str, lang: str, claims: list, recs: list, marks: list, level: str) -> str:
    f = packet.facts[f"{key}:played"]
    best = packet.facts.get(f"{key}:best")
    tactics = packet.facts.get(f"{key}:tactics") or {}
    missed = packet.facts.get(f"{key}:bestTactics") or {}
    label, san, who = f["moveNumber"], f["san"], _mover(lang, f["side"])
    kind = CLASS[lang].get(f.get("classification") or "", f.get("classification") or "")
    vi = lang == "vi"
    summary = (f"{label}{san} của {who} là {kind}." if vi else f"{who}'s {label}{san} is {kind}.") if kind else (f"{who} đi {label}{san}." if vi else f"{who} played {label}{san}.")
    if f.get("winChanceBefore") is not None and f.get("winChanceAfter") is not None:
        way = "lên" if f["winChanceAfter"] > f["winChanceBefore"] else "xuống" if f["winChanceAfter"] < f["winChanceBefore"] else "vẫn là"
        claims.append(dict(text=(f"Cơ hội thắng của {who} từ {_pct(f['winChanceBefore'])} {way} {_pct(f['winChanceAfter'])} sau {san}." if vi else
                                 f"{who}'s winning chance went from {_pct(f['winChanceBefore'])} to {_pct(f['winChanceAfter'])} after {san}."), evidenceIds=[f"{key}:played"]))
    if best and not best.get("samePlayed") and best.get("san"):
        line = f"pv:{key}:best"
        text = (f"Stockfish chọn {best['san']}" if vi else f"Stockfish preferred {best['san']}") + (
            f" ({'cơ hội thắng' if vi else 'winning chance'} {_pct(best['winChance'])})." if best.get("winChance") is not None else ".")
        claims.append(dict(text=text, evidenceIds=[f"{key}:best"]))
        if line in packet.lines:
            why = (f"Đây là biến đã được Stockfish kiểm tra: {' '.join(packet.lines[line]['san'][:4])}." if vi else
                   f"This is the line Stockfish checked: {' '.join(packet.lines[line]['san'][:4])}.")
            recs.append(dict(san=packet.lines[line]["san"][0], pvId=line, why=why))
            marks.append({"from": best["uci"][:2], "to": best["uci"][2:4], "evidenceId": f"{key}:best"})
        if missed.get("motifs"):
            claims.append(dict(text=(f"{best['san']} có {_motifs(lang, missed['motifs'])}." if vi else f"{best['san']} had {_motifs(lang, missed['motifs'])}."), evidenceIds=[f"{key}:bestTactics"]))
    if f.get("opponentBestReply") and level != "beginner" or (f.get("opponentBestReply") and f.get("classification") in ("mistake", "blunder", "miss")):
        reply = f["opponentBestReply"]
        claims.append(dict(text=(f"Sau {san}, đối thủ có thể đáp {reply}." if vi else f"After {san}, the opponent can answer {reply}."), evidenceIds=[f"{key}:played"]))
    if tactics.get("undefendedAfter"):
        claims.append(dict(text=(f"Sau nước này, quân ở {', '.join(tactics['undefendedAfter'])} bị tấn công mà không được bảo vệ." if vi else
                                 f"After this move, the piece on {', '.join(tactics['undefendedAfter'])} is attacked and undefended."), evidenceIds=[f"{key}:tactics"]))
    marks.insert(0, {"from": f["uci"][:2], "to": f["uci"][2:4], "evidenceId": f"{key}:played"})
    return summary


def answer(packet, kind: str, question: str = "") -> dict:
    lang, level = packet.language, packet.level
    vi = lang == "vi"
    claims: list = []
    recs: list = []
    marks: list = []
    unsure = [NOTE[lang]]
    if packet.scope == "move":
        key = f"ply{packet.ply}"
        summary = _move(packet, key, lang, claims, recs, marks, level)
        if kind == "best":
            best = packet.facts.get(f"{key}:best") or {}
            for k, f in packet.facts.items():
                if k.startswith(f"{key}:cand") and f.get("san") and len(claims) < 6:
                    claims.append(dict(text=(f"Phương án khác: {f['san']} ({f.get('eval')})." if vi else f"Another option: {f['san']} ({f.get('eval')})."), evidenceIds=[k]))
            if best.get("samePlayed"):
                summary += " Nước đã đi cũng là nước tốt nhất." if vi else " The move played was also the best one."
                line = f"pv:{key}:best"
                if line in packet.lines and not recs:  # the best line can be replayed also when it was played
                    why = (f"Biến Stockfish đã kiểm tra: {' '.join(packet.lines[line]['san'][:4])}." if vi else f"The line Stockfish checked: {' '.join(packet.lines[line]['san'][:4])}.")
                    recs.append(dict(san=packet.lines[line]["san"][0], pvId=line, why=why))
        tries = [k for k in packet.facts if k.startswith(f"{key}:try")]
        for k in tries:
            f = packet.facts[k]
            claims.append(dict(text=(f"Đã kiểm tra {f['san']}: cơ hội thắng {_pct(f['winChance'])}." if vi else f"Checked {f['san']}: winning chance {_pct(f['winChance'])}."), evidenceIds=[k]))
        if kind == "question" and not tries:
            unsure.append("Chế độ mẫu không trả lời câu hỏi tự do; đây là các dữ kiện đã kiểm tra của nước này." if vi else
                          "Template mode cannot answer free questions; these are the checked facts of this move.")
    elif packet.scope == "game":
        info = packet.facts["game:info"]
        summary = (f"Ván {info['white']} – {info['black']} kết thúc {info['result']}." if vi else f"{info['white']} – {info['black']} ended {info['result']}.")
        for side in ("white", "black"):
            s = packet.facts.get(f"game:{side}") or {}
            if s.get("accuracy") is not None:
                claims.append(dict(text=(f"Độ chính xác của {SIDE[lang][side]}: {s['accuracy']}%." if vi else f"{SIDE[lang][side]}'s accuracy: {s['accuracy']}%."), evidenceIds=[f"game:{side}"]))
        if "game:opening" in packet.facts and packet.facts["game:opening"].get("name"):
            o = packet.facts["game:opening"]
            claims.append(dict(text=(f"Khai cuộc: {o['name']}." if vi else f"Opening: {o['name']}."), evidenceIds=["game:opening"]))
        for ply in (packet.facts.get("game:turningPoints") or {}).get("plies") or []:
            f = packet.facts[f"ply{ply}:played"]
            text = (f"Bước ngoặt: {f['moveNumber']}{f['san']} ({CLASS[lang].get(f.get('classification') or '', '')}), mất {f['winChanceLoss']}% cơ hội thắng." if vi else
                    f"Turning point: {f['moveNumber']}{f['san']} ({CLASS[lang].get(f.get('classification') or '', '')}), losing {f['winChanceLoss']}% winning chance.")
            if len(claims) < 8:
                claims.append(dict(text=text, evidenceIds=[f"ply{ply}:played"]))
        if packet.learner:
            s = packet.facts.get(f"game:{packet.learner}") or {}
            phases = {k: v for k, v in (s.get("phaseAccuracy") or {}).items() if v is not None}
            if phases:
                low = min(phases, key=phases.get)
                summary += (f" Giai đoạn yếu nhất của bạn: {PHASE[lang][low]} ({phases[low]}%)." if vi else f" Your weakest phase: the {PHASE[lang][low]} ({phases[low]}%).")
    else:
        sample = packet.facts["plan:sample"]
        if not sample.get("enough"):
            summary = (f"Mới có {sample['reviewedGames']} ván đã phân tích, cần ít nhất {sample['minimum']} để nói về điểm yếu lặp lại." if vi else
                       f"Only {sample['reviewedGames']} reviewed games; at least {sample['minimum']} are needed to name recurring weaknesses.")
        else:
            summary = (f"Kế hoạch dựa trên {sample['reviewedGames']} ván đã phân tích." if vi else f"The plan is based on {sample['reviewedGames']} reviewed games.")
        for k, f in packet.facts.items():
            if k.startswith("plan:weakness"):
                detail = PHASE[lang].get(f.get("detail") or "", MOTIF[lang].get(f.get("detail") or "", f.get("detail") or ""))
                claims.append(dict(text=WEAK[lang][f["kind"]].format(detail=detail, value=f[WEAKNESS_FIGURE[f["kind"]]], games=f["games"]), evidenceIds=[k]))
        unsure.append("Kế hoạch không hứa hẹn tăng hệ số." if vi else "The plan does not promise a rating gain.")
    return dict(summary=summary, claims=claims[:8], recommendations=recs[:3], boardAnnotations=marks[:6], uncertainties=unsure[:5])
