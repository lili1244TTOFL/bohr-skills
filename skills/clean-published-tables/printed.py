"""Exact inverse rounding for explicitly authorized nearest/even printed comparisons."""
from decimal import Decimal
from fractions import Fraction
from ledger import number

def reading(token,formula):
    """Return (reported centre, target step, low, high, both_ends_included)."""
    value=number(token)
    step=Fraction(10)**Decimal(token).as_tuple().exponent
    a,b,c,d=map(number,formula)
    if not b or not c: raise ValueError('zero scale')
    centre=(value-a)*b/c+d
    width=abs(b/c)*step
    return centre,width,centre-width/2,centre+width/2,(value/step)%2==0

def compatible(items):
    items=list(items)
    if not items: raise ValueError('empty group')
    lo=max(z[2] for z in items)
    hi=min(z[3] for z in items)
    if lo!=hi: return lo<hi
    return all(closed or left<lo<right for _,_,left,right,closed in items)
