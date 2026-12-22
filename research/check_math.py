"""Independent spot checks for the threshold, Wilson bound and binomial calculations."""
from scipy.stats import binom
from analyze import minimum, wilson
import math
for n,kstar in [(200,196),(1000,962),(5000,4776)]:
    assert minimum(n)==kstar
    assert wilson(kstar,n)>=.95 and wilson(kstar-1,n)<.95
    for p in [.94,.95,.96]:
        c0=math.ceil(.95*n)
        assert 0<=binom.sf(kstar-1,n,p)<=binom.sf(c0-1,n,p)<=1
assert abs(wilson(960,1000)-.9485)<.0002
assert abs(binom.sf(961,1000,.94)-.001213225)<1e-8
assert abs(binom.sf(4775,5000,.95)-.0472036817)<1e-8
print('Math checks passed.')
