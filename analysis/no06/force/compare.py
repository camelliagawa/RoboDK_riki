# -*- coding: utf-8 -*-
"""no06: 区間ごとの荷重（run_loads.py）と断面の削れ量（danmen_analyze.py）を並べる。
測定位置 050/100/150mm はアゴから測った刃長方向の位置と仮定（刃長 179.8mm を 10 区間に等分）。"""
import os
import numpy as np, pandas as pd
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.rcParams['font.family'] = ['Yu Gothic', 'Meiryo', 'sans-serif']
H = os.path.dirname(os.path.abspath(__file__))
L = pd.read_csv(os.path.join(H, 'no06_section_loads.csv'))
T = pd.read_csv(os.path.join(H, '..', 'no06_danmen', 'no06_thickness.csv'))
BLADE = 179.8
POS = {'050mm': 50, '100mm': 100, '150mm': 150}
sec_of = lambda x: min(10, int(x / BLADE * 10) + 1)

rows = []
for pos, x in POS.items():
    s = sec_of(x)
    for k in range(1, 6):
        lab = f'{k}回研磨'
        prev = '研磨前' if k == 1 else f'{k-1}回研磨'
        g = lambda st, d, c: float(T[(T.position == pos) & (T.set == st) & (T.dist_mm == d)][c].iloc[0])
        r = dict(position=pos, section=s, round=k)
        for face in ('HaR', 'HaL'):
            q = L[(L['round'] == k) & (L.face == face) & (L.section == s)].iloc[0]
            r[f'load_{face}_N'] = q.load_top30_N
            r[f'impulse_{face}_Ns'] = q.impulse_Ns
        for d in (0, 0.5, 1):
            # この回で薄くなった量（前の回との差）[μm]、正=薄くなった
            r[f'thin_{d}mm_um'] = round(-(g(lab, d, 'diff_um') - (0 if k == 1 else g(prev, d, 'diff_um'))), 1)
        for d in (0, 0.5, 1, 10):
            r[f'thin_total_{d}mm_um'] = round(-g(lab, d, 'diff_um'), 1)
        for side in ('R', 'L'):
            r[f'removed_total_{side}_0.5mm_um'] = g(lab, 0.5, f'removed_{side}_um')
        rows.append(r)
C = pd.DataFrame(rows)
C.to_csv(os.path.join(H, 'no06_force_vs_removal.csv'), index=False, encoding='utf-8-sig')
pd.set_option('display.width', 250)
print(C[['position','section','round','load_HaR_N','load_HaL_N','impulse_HaR_Ns','impulse_HaL_Ns','thin_0mm_um','thin_0.5mm_um','thin_1mm_um','thin_total_0mm_um','thin_total_10mm_um','removed_total_R_0.5mm_um','removed_total_L_0.5mm_um']].to_string(index=False))

# 図
fig, axs = plt.subplots(1, 3, figsize=(18, 5.2))
xs = (np.arange(10) + 0.5) * BLADE / 10
for face, col in (('HaR', '#dc2626'), ('HaL', '#2563eb')):
    for k in range(1, 6):
        q = L[(L['round'] == k) & (L.face == face)].sort_values('section')
        axs[0].plot(xs, q.load_top30_N, '-o', ms=3, color=col, alpha=0.25 + 0.15 * k,
                    label=f'{"右面" if face=="HaR" else "左面"} {face}' if k == 5 else None)
for pos, x in POS.items():
    axs[0].axvline(x, color='gray', ls=':', lw=1)
    axs[0].text(x, 5.6, pos, ha='center', fontsize=9, color='gray')
axs[0].set_ylim(5.3, 10.5)
axs[0].set_xlabel('アゴからの位置 [mm]（10区間の中央）')
axs[0].set_ylabel('荷重 [N]（区間の上位30%平均、air 差引）')
axs[0].set_title('区間ごとの荷重（1〜5回を重ね描き、濃いほど後の回）')
axs[0].legend(fontsize=9); axs[0].grid(alpha=0.3)

cols = {'050mm': '#16a34a', '100mm': '#ea580c', '150mm': '#7c3aed'}
for pos in POS:
    q = C[C.position == pos]
    axs[1].plot(q['round'], q.thin_total_0mm_um, '-o', color=cols[pos], label=f'{pos} 先端')
    axs[1].plot(q['round'], q['thin_total_0.5mm_um'], '--s', ms=4, color=cols[pos], label=f'{pos} 刃先から0.5mm')
axs[1].set_xlabel('研磨回'); axs[1].set_ylabel('研磨前から薄くなった量 [μm]')
axs[1].set_title('厚みの減り（累計）'); axs[1].legend(fontsize=8); axs[1].grid(alpha=0.3)
axs[1].set_xticks(range(1, 6))

w = 0.25
for i, pos in enumerate(POS):
    q = C[C.position == pos]
    axs[2].bar(q['round'] + (i - 1) * w, q.thin_0mm_um, w, color=cols[pos], label=pos)
axs[2].set_xlabel('研磨回'); axs[2].set_ylabel('その回で薄くなった量 [μm]（先端）')
axs[2].set_title('1回ごとの減り（先端）'); axs[2].legend(fontsize=9)
axs[2].grid(alpha=0.3, axis='y'); axs[2].set_xticks(range(1, 6))
fig.tight_layout()
fig.savefig(os.path.join(H, 'no06_force_vs_removal.png'), dpi=130)
print('saved')
