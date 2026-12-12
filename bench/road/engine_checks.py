"""Run before freezing with the separate routing environment."""
from build import independent, snap, cKDTree, meters, OUT
import json

graph={0:[(1,2)],1:[(2,5)],2:[(3,2)],3:[(0,7)],4:[]}
assert independent(graph,0,3)==9 and independent(graph,3,0)==7
assert independent(graph,0,4) is None
assert snap(cKDTree([[0,0]]),[126,0]) is None
# Real crossing of the Weser, opposite banks in central Bremen.
t=json.loads((OUT/'bremen.json').read_text())
a=[8.794,53.076];b=[8.788,53.071]
idx=lambda xy:min(range(len(t['xy'])),key=lambda i:meters(xy,t['xy'][i]))
i,j=idx(a),idx(b)
print('Weser',i,j,t['xy'][i],t['xy'][j],meters(t['xy'][i],t['xy'][j]),t['mm'][i][j]/1000)
assert t['mm'][i][j]/1000>1.15*meters(t['xy'][i],t['xy'][j])
