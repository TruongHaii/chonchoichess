"""Reviews of an older scoring version get the current accuracy from their stored evaluations, without the engine."""
from sqlalchemy import select

from app.analysis import scoring
from app.analysis.scoring import Eval
from app.db.models import AnalysisRun, MoveAnalysis
from app.services.rescore import rescore


def age(factory, run_id):
    """Turn a fresh review into one made with the earlier accuracy formula."""
    with factory.begin() as db:
        run = db.get(AnalysisRun, run_id)
        run.versions_json = {**run.versions_json, "scoring": "scoring_v1", "accuracy": "public_formula_v1"}
        run.cache_key = "old-key"
        run.summary_json = {**run.summary_json, "white": {**run.summary_json["white"], "accuracy": 1.0}}
        for move in run.moves:
            move.accuracy = 1.0


def test_an_old_review_gets_a_recalculated_copy_and_stays_as_it_was(client, reviewed):
    factory = client.app.state.factory
    review = reviewed()
    age(factory, review["id"])

    assert rescore(factory) == 1
    assert rescore(factory) == 0  # once is enough

    game = client.get(f"/api/v1/games/{review['gameId']}").json()
    new = client.get(f"/api/v1/analyses/{game['latestRunId']}").json()
    assert new["id"] != review["id"] and new["versions"]["scoring"] == scoring.VERSION and new["versions"]["accuracy"] == scoring.ACCURACY_ALGORITHM
    for move in new["moves"]:
        loss = scoring.accuracy_loss(Eval(**move["positionBefore"]), Eval(**move["positionAfter"]), move["side"] == "white")
        assert move["accuracy"] == scoring.move_accuracy(loss)
    white = [m["accuracy"] for m in new["moves"] if m["side"] == "white"]
    assert new["summary"]["white"]["accuracy"] == scoring.aggregate(white)
    # Everything but the accuracy is the stored review: no new search.
    assert [(m["classification"], m["best"], m["played"]) for m in new["moves"]] == [(m["classification"], m["best"], m["played"]) for m in review["moves"]]

    with factory() as db:
        old = db.get(AnalysisRun, review["id"])
        assert old.versions_json["scoring"] == "scoring_v1" and old.summary_json["white"]["accuracy"] == 1.0
        assert set(db.scalars(select(MoveAnalysis.accuracy).where(MoveAnalysis.run_id == review["id"]))) == {1.0}


def test_asking_for_the_same_review_again_reuses_the_recalculated_one(client, reviewed):
    factory = client.app.state.factory
    review = reviewed()
    with factory.begin() as db:
        run = db.get(AnalysisRun, review["id"])
        run.versions_json = {**run.versions_json, "scoring": "scoring_v1"}
        run.cache_key = "old-key"
    rescore(factory)
    latest = client.get(f"/api/v1/games/{review['gameId']}").json()["latestRunId"]
    again = client.post(f"/api/v1/games/{review['gameId']}/analyses", json={}).json()
    assert latest != review["id"] and again["id"] == latest and again["status"] == "completed"


def test_current_and_unfinished_reviews_are_left_alone(client, reviewed):
    reviewed()
    assert rescore(client.app.state.factory) == 0
