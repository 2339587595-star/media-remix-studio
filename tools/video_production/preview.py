import sys,cv2,numpy as np; sys.path.insert(0,'.'); import importlib,os; b=importlib.import_module(os.environ.get("BUILD","build_v01"))
ts=[float(x) for x in sys.argv[2:]]; out=sys.argv[1]; tiles=[]
for t in ts:
    im=cv2.resize(b.render(t),(640,360)); cv2.putText(im,f"{t:.2f}",(8,24),cv2.FONT_HERSHEY_SIMPLEX,.7,(80,220,255),2); tiles.append(im)
while len(tiles)%3: tiles.append(np.zeros_like(tiles[0]))
rows=[np.hstack(tiles[i:i+3]) for i in range(0,len(tiles),3)]; cv2.imencode('.jpg',np.vstack(rows))[1].tofile(out); print(out)
