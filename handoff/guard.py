"""Block approval if the ledger shows any failed proposals, even after a valid retry."""

from drive.inputs import require


def initial_draft(snapshot, order):
    require(len(snapshot["drafts"]) == 1 and snapshot["drafts"][0]["order"] == order and
            [x["status"] for x in snapshot["events"]] == ["seeded", "draft"], "Unexpected initial draft")
    return snapshot["drafts"][0]["path"]
