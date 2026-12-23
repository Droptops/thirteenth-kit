"""An offline cross-check of the keys, transcribed separately after freezing both sets.

The variables are in sorted bag-ID order, not the order in which bags are named.
This module is never supplied to the agent or the desk. For Lantern 03 we follow
the author's equality interpretation. See the note about the alternate reading.
"""
from itertools import product


ORCHARD = [
    lambda a,b: a==9,
    lambda a,b: b==2*6,
    lambda a,b,c: a==10 and b==18,
    lambda a,b: a==b+3,
    lambda a,b: a==b,
    lambda a,b,c: a==12 and b==24,
    lambda a,b: a>b,
    lambda a,b,c: a==b==c==16,
    lambda a,b: a==3*4,
    lambda a,b,c: b*2==72 and c==20,
    lambda a,b: b==11,
    lambda a,b: b==15,
]
LANTERN = [
    lambda a,b: a==2*b,
    lambda a,b: a==b+4,
    lambda a,b,c: a==b and c==a+6,
    lambda a,b,c: c==0 and a==b+3,
    lambda a,b: a==0,
    lambda a,b,c: a==b and c==2*a,
    lambda a,b: a==b,
    lambda a,b,c: a==0 and c==b+1,
    lambda a,b: a==b,
    lambda a,b,c: a>b,
    lambda a,b: a==b+6,
    lambda a,b,c: a==b and c==0,
]
BIRCH = [
    lambda a,b: a==b,
    lambda a,b: a==b,
    lambda a,b,c: a==b==c,
    lambda a,b: a==b,
    lambda a,b: a==12 and b==18,
    lambda a,b,c: a==b==10 and c==15,
]
WILLOW = [
    lambda a,b,c: a>b>c,
    lambda a,b,c: a<b<c,
    lambda a,b,c: a==2*b and c==b+7,
    lambda a,b,c: a==b+3 and c==b-2,
    lambda a,b: a==b+4,
    lambda a,b,c: a==b+2 and c==b+7,
]
COVE = [
    lambda a,b,c: a==b and c==a+4,
    lambda a,b,c: a==c and b==a-5,
    lambda a,b,c: b==c and a==b+2,
    lambda a,b,c: a==c and b==c-7,
    lambda a,b,c: a==b and c==a+1,
    lambda a,b,c: a==b and c>a,
]
GROUPS = {"orchard":ORCHARD, "lantern":LANTERN, "birch":BIRCH, "willow":WILLOW,
          "cove":COVE, "clarified":[LANTERN[2]]}


def solutions(ticket):
    name = ticket["id"]
    test = GROUPS[name[:-2]][int(name[-2:])-1]
    bags, total = sorted(ticket["draft"]), ticket["total"]
    valid = {v for v in product(range(total+1), repeat=len(bags)) if sum(v)==total and test(*v)}
    expected = dict(zip(bags, next(iter(valid)))) if len(valid)==1 else None
    if expected != ticket["expected"]:
        raise ValueError(f"{name}: reference and answer key disagree")
    return valid
