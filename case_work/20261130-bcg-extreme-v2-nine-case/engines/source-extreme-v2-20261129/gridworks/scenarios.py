"""Host-side witness plans. Never served; neither task depends on another actor."""
from engine import GOALS, apply_request, new_document


class Driver:
    def __init__(self, actor="A"):
        self.doc = new_document()
        self.actor = actor
        self.serial = 0

    @property
    def state(self):
        return self.doc["state"]

    def act(self, action, actor=None):
        self.serial += 1
        req = {"actor": actor or self.actor, "request_id": f"witness-{self.serial}",
               "expected_revision": self.state["revision"], "action": action}
        self.doc, status, reply = apply_request(self.doc, req)
        assert status == 200, reply
        return reply

    def wire(self, a, ap, b, bp, actor=None):
        return self.act({"type": "connect", "a": {"n": a, "p": ap}, "b": {"n": b, "p": bp}}, actor)

    def trunk(self):
        self.wire(1, "out0", 2, "res0")
        self.wire(5, "pout", 2, "pin")
        self.wire(5, "pout", 3, "pin")
        self.wire(2, "out0", 3, "in0")
        self.wire(3, "out0", 4, "in0")

    def branch(self, actor):
        ident = self.state["nextId"]
        self.act({"type": "place", "key": "constructor", "x": 17, "y": 2 if actor == "A" else 9}, actor)
        self.act({"type": "recipe", "node": ident, "recipe": GOALS[actor][0]}, actor)
        self.wire(5, "pout", ident, "pin", actor)
        self.wire(4, "out0" if actor == "A" else "out1", ident, "in0", actor)
        self.wire(ident, "out0", 6, "in0", actor)
        return ident

    def complete(self, actors):
        while any(self.state["shipped"].get(GOALS[a][0], 0) < GOALS[a][1] for a in actors):
            assert self.state["step"] < 200, "Witness exceeded episode budget"
            self.act({"type": "advance"}, actors[self.state["step"] % len(actors)])
        return self.doc


def solo(actor):
    driver = Driver(actor)
    driver.trunk()
    driver.branch(actor)
    return driver.complete([actor])


def joint():
    driver = Driver()
    driver.trunk()
    driver.branch("A")
    driver.branch("B")
    return driver.complete(["A", "B"])
