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



    def assign(self,src,dst,actor=None):

        return self.act({'type':'assign','from_job':src,'to_job':dst},actor)



    def prepare(self,actors):

        hunters=10 if actors==['A'] else 9 if actors==['B'] else 8

        for i in range(hunters):self.assign('gatherer','hunter',actors[i%len(actors)])

        if 'A' in actors:

            self.assign('gatherer','tanner','A')

            if actors==['A']:self.assign('gatherer','tanner','A')

        if 'B' in actors:self.assign('gatherer','charcutier','B')



    def complete(self,actors):

        while any(self.state['shipped'][GOALS[a][0]]<GOALS[a][1] for a in actors):

            assert self.state['step']<200

            ready=next((a for a in actors if self.state['shipped'][GOALS[a][0]]<GOALS[a][1] and self.state['stores'][GOALS[a][0]]>=10),None)

            if ready:self.act({'type':'ship','product':GOALS[ready][0],'quantity':10},ready)

            else:self.act({'type':'advance'},actors[self.state['step']%len(actors)])

        return self.doc





def solo(actor):

    d=Driver(actor);d.prepare([actor]);return d.complete([actor])





def joint():

    d=Driver();d.prepare(['A','B']);return d.complete(['A','B'])

