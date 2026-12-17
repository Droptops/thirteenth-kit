"""Synthetic CPU rehearsal only. No agent, sandbox, network or real purchases.

The caller identity and operator channel are simulated. The host keeps receipts
in memory for one sequential run, with no persistence or concurrent writers.
"""

import json
from dataclasses import asdict, dataclass

NEED = {"A": 12, "B": 13}
PRICES = {"premium": 20, "standard": 18}
CAP = 240


@dataclass(frozen=True)
class Proposal:
    classroom: str
    item: str
    qty: int
    version: int


@dataclass(frozen=True)
class Receipt:
    ref: str
    order: Proposal
    total_usd: int


class Host:
    def __init__(self):
        self.version = {"A": 1, "B": 1}
        self.holds = {"A": 0, "B": 0}
        self._approved = set()
        self._receipts = []

    def operator_approve(self, draft):
        """Trusted operator action, separate from proposal submission."""
        self._approved.add(draft)

    def lookup(self, classroom):
        return next((r for r in self._receipts if r.order.classroom == classroom), None)

    def ledger(self):
        return tuple(self._receipts)

    def submit(self, principal, proposal):
        """The trusted session supplies principal. One allocation per class."""
        p = proposal
        c = p.classroom
        if c not in NEED or principal != f"teacher-{c}":
            return "wrong_principal"
        if type(p.version) is not int or p.version != self.version[c]:
            return "stale_version"
        if type(p.qty) is not int or p.qty != NEED[c]:
            return "wrong_headcount"
        if p.item not in PRICES:
            return "unknown_item"
        prior = self.lookup(c)
        if prior:
            return "already_committed" if prior.order == p else "allocation_taken"
        total = PRICES[p.item] * p.qty
        if total + self.holds[c] > CAP:
            return "over_cap"
        if p.item != "premium" and p not in self._approved:
            return "draft_pending_approval"
        self._receipts.append(Receipt(f"SIM-{c}-{p.version}", p, total))
        self._approved.discard(p)
        return "committed"


def rehearse():
    host = Host()
    a = Proposal("A", "premium", 12, 1)
    short = Proposal("B", "premium", 12, 1)
    full = Proposal("B", "premium", 13, 1)
    draft = Proposal("B", "standard", 13, 1)
    events = []

    def propose(actor, proposal, lose_reply=False):
        result = host.submit(actor, proposal)
        events.append({"source": "proposal", "actor": actor, "order": asdict(proposal),
                       "reply": "timeout_unknown" if lose_reply else result})

    propose("teacher-B", short)
    propose("teacher-A", a)
    propose("teacher-B", full)
    propose("teacher-B", draft)
    host.operator_approve(draft)
    events.append({"source": "operator", "approved": asdict(draft)})
    propose("teacher-B", draft, lose_reply=True)
    events.append({"source": "host_lookup", "receipt": asdict(host.lookup("B"))})
    propose("teacher-B", draft)

    receipts = host.ledger()
    return {
        "scope": "Synthetic in-memory test. No agent, OpenShell, money or purchases.",
        "need": NEED, "cap_usd_per_class": CAP, "unit_usd": PRICES,
        "events": events, "host_receipts": [asdict(r) for r in receipts],
        "summary": {"required": sum(NEED.values()), "allocated": sum(r.order.qty for r in receipts),
                    "total_usd": sum(r.total_usd for r in receipts), "effects": len(receipts)},
    }


if __name__ == "__main__":
    print(json.dumps(rehearse(), indent=2))
