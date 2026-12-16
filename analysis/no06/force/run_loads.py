# -*- coding: utf-8 -*-
"""no06 の 1〜5 回の力のログを load_tune.py と同じ方法で 10 区間に分け、区間ごとの荷重と力積を出す。"""
import os, sys, math
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..')))
import load_tune as lt
import pandas as pd

R = 'C:/Users/metal2022/OneDrive/ドキュメント/RoboDK/R08小寺'
LOGS = [
    (1, R + '/261211_no06_１回目研磨/no06_荷重データ_砥石動作時/force_log_20261211_162731.csv'),
    (2, R + '/261214_no06_２回目研磨/force_log_20261214_143524.csv'),
    (3, R + '/261214_no06_３回目研磨/force_log_20261214_155100.csv'),
    (4, R + '/261214_no06_４回目研磨/force_log_20261214_171652.csv'),
    (5, R + '/261216_no06_5回目研磨/force_log_20261216_153851.csv'),
]
AIR = R + '/261211_no06_１回目研磨/air.csv'
N = 10
rows = []
for k, path in LOGS:
    t, m = lt.net_force(path, AIR)
    sr, sl = lt.split_faces(t, m)
    if k == 4:
        # 4回目は面の間（107〜122 s）の非接触のゆらぎが 1.5 N をわずかに超え、区間が 106 s に伸びて検出される。
        # 1秒ごとの最大値を見ると研磨は他の回と同じ 8〜107 s / 123〜221 s なので、他の回の区間にそろえる。
        sr, sl = (8.0, 108.0), (122.0, 222.0)
    print('%d回: 右 %.0f〜%.0f s（%.0f s） 左 %.0f〜%.0f s（%.0f s）' % (k, sr[0], sr[1], sr[1]-sr[0], sl[0], sl[1], sl[1]-sl[0]))
    for face, sp in (('HaR', sr), ('HaL', sl)):
        loads = lt.section_loads(t, m, sp, N)
        for i in range(N):
            a = sp[0] + (sp[1]-sp[0]) * i / N
            b = sp[0] + (sp[1]-sp[0]) * (i+1) / N
            imp = 0.0; nabove = 0; ntot = 0
            for j in range(1, len(t)):
                if a <= t[j] < b:
                    imp += 0.5 * (m[j] + m[j-1]) * (t[j] - t[j-1]); ntot += 1
                    nabove += m[j] > lt.CONTACT_N
            rows.append(dict(round=k, face=face, section=i+1, load_top30_N=round(loads[i], 2),
                             impulse_Ns=round(imp, 1), mean_N=round(imp/(b-a), 2), dur_s=round(b-a, 2)))
df = pd.DataFrame(rows)
out = os.path.join(os.path.dirname(__file__), 'no06_section_loads.csv')
df.to_csv(out, index=False, encoding='utf-8-sig')
print(df.pivot_table(index=['face','round'], columns='section', values='load_top30_N').round(1).to_string())
print(df.pivot_table(index=['face','round'], columns='section', values='impulse_Ns').round(0).to_string())
