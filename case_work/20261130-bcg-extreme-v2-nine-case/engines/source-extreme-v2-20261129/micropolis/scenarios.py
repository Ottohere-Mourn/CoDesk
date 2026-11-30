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



    def build(self,kind,x,y,actor=None):

        return self.act({'type':'build','kind':kind,'x':x,'y':y},actor)



    def trunk(self):

        for x in range(1,17): self.build('road',x,7)

        for y in range(2,6): self.build('wire',5,y)

        for x in range(5,17): self.build('wire',x,6)



    def branch(self,actor):

        kind,y=GOALS[actor][0],2 if actor=='A' else 9

        for x in (10,15):

            if y==2:

                self.build('road',x+1,6,actor);self.build('road',x+1,5,actor)

                self.build('wire',x+1,5,actor)

            else:

                self.build('road',x+1,8,actor)

                self.build('wire',x+1,7,actor);self.build('wire',x+1,8,actor)

            self.build(kind,x,y,actor)



    def complete(self,actors):

        from engine import score_state

        while any(score_state(self.state)[a]<1 for a in actors):

            assert self.state['step']<200

            self.act({'type':'advance'},actors[self.state['step']%len(actors)])

        return self.doc





def solo(actor):

    d=Driver(actor);d.trunk();d.branch(actor);return d.complete([actor])





def joint():

    d=Driver();d.trunk();d.branch('A');d.branch('B');return d.complete(['A','B'])

