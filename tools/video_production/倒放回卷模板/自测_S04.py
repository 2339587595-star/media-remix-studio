# 自测：用 S04 自己前 0.8 秒 + 本模板参数，重建 S04 0–1.8 秒，与原片逐帧比
import json,numpy as np,cv2,rewind as R
import glob
src=glob.glob(r"E:/VideoMaterials/文件传输助手_2026-10-22新增/视频/岸枝*.mp4")[0]
cfg={"bpm":129.2,"段":[{"类型":"正放","源文件":src,"入点":0.0,"出点":0.8333},
                       {"类型":"倒带","从":13/30,"回到":10/30,"帧数":3,"模糊":False},
                       {"类型":"正放","源文件":src,"入点":0.10,"出点":0.10+23/30,"停顿":[[9/30,3]]}]}
json.dump(cfg,open("自测_S04清单.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
fr,log,_=R.build(cfg); print("\n".join(log))
ref=R.read(src,0,1.8)
n=min(len(fr),len(ref)); d=[np.abs(cv2.resize(fr[i],(192,108)).astype(int)-cv2.resize(ref[i],(192,108))).mean() for i in range(n)]
print("帧数 我",len(fr),"原",len(ref)); print("逐帧差(0–255):"," ".join(f"{x:.0f}" for x in d))
print(f"中位差 {np.median(d):.1f}  ；倒带段(25-27)差 {np.mean(d[25:28]):.1f}  ；回放段(28-53)差 {np.mean(d[28:54]):.1f}")
