# -*- coding: utf-8 -*-
"""
刃先断面（Talysurf / Metrology 4.0 の X-Z テキスト）を研磨回ごとに重ねて比べるツール。

hasaki-danmen.html（刃先断面グラフ作成ツール）と同じ手順で断面を作る:
  1. 右面(R)・左面(L)の txt を読み、メタ情報から Z の向き（上が正）を決める
  2. 刃先（触針が刃先から落ちる角）を検出
  3. 測定座標の上下間隔を保ったまま R/L を合成（刃先=X0、先端の上下中点=Z0）
  4. 基準（最初のセット）に対し、刃先から [match_from, match_to] mm（既定 18〜28）の区間で
     傾き＋Z移動を最小二乗で合わせる（研磨で削れない峰側で合わせる。
     no06 では刃先から 5〜16 mm の切刃面も削れていたので、それより峰側にした）
そのうえで、刃先からの距離ごとの厚み・刃角・基準との差、面ごとの削れ量を出す。

使い方:
  python danmen_analyze.py config.json [--out 出力フォルダ] [--no-show]

  config.json の書式:
    {
      "name": "no06",
      "positions": ["050mm", "100mm", "150mm"],
      "sets": [
        {"label": "研磨前", "dir": "D:/.../261211_no06_0回目研磨（研磨前）", "prefix": "no06"},
        {"label": "1回研磨", "dir": "D:/.../261211_no06_1回目研磨", "prefix": "no06"},
        {"label": "手研磨", "dir": "C:/.../手研磨", "prefix": "te", "reference": true}
      ]
    }
  各フォルダから  <prefix>_<position>_R *.txt / <prefix>_<position>_L *.txt  を探す（サブフォルダは見ない）。
  "reference": true のセットは別の包丁（比較用）。削れ量の推移からは除く。

出力（--out、既定は config と同じ場所の <name>_danmen/）:
  <name>_<pos>_section.png   断面の重ね描き（全体と刃先付近の拡大）
  <name>_<pos>_change.png    厚み・基準との厚みの差・面ごとの削れ量
  <name>_thickness.csv       位置×セット×距離ごとの厚み・刃角・差・面ごとの削れ量
  <name>_summary.csv         位置×セットごとの代表値（刃先からの後退量など）
依存: numpy, pandas, matplotlib
"""

import argparse
import glob
import json
import math
import os
import re
import sys

import numpy as np
import pandas as pd

REVERSE_Z_OFFSET = 16.036  # hasaki-danmen.html と同じ（逆向き触針の高さ補正 [mm]）
DISTANCES = [0, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 1, 2, 3, 5, 10, 15, 20]


# ---------------------------------------------------------------- 読み込み

def read_profile(path):
    """txt を読み、x 昇順の (x, z, meta) を返す。UTF-16 / UTF-8 どちらでも可。"""
    with open(path, 'rb') as f:
        head = f.read(4)
    enc = 'utf-16' if head[:2] in (b'\xff\xfe', b'\xfe\xff') or (len(head) > 3 and head[1] == 0) else 'utf-8'
    df = pd.read_csv(path, sep='\t', header=None, encoding=enc, dtype=str,
                     names=list(range(8)), engine='c', on_bad_lines='skip')
    x = pd.to_numeric(df[0], errors='coerce').to_numpy()
    z = pd.to_numeric(df[1], errors='coerce').to_numpy()
    ok = np.isfinite(x) & np.isfinite(z)
    meta = {}
    sub = df[ok & df[2].notna()]
    for _, row in sub.iterrows():
        key = str(row[2]).strip()
        if key and key not in meta:
            meta[key] = ' '.join(str(v).strip() for v in row[3:] if isinstance(v, str) and v.strip())
    x, z = x[ok], z[ok]
    if x[0] > x[-1]:
        x, z = x[::-1].copy(), z[::-1].copy()
    return x, z, meta


def guess_z(side, meta):
    """高さ（上が正）への変換: height = (-z if invert else z) + offset"""
    reverse = meta.get('StylusTipName') == 'Reverse' or meta.get('GaugeBias') == 'Reverse'
    t = meta.get('CoordinateSystemToProfileTransformation') or meta.get('Met4CoordinateSystemToProfileTransformation')
    flip = None
    if t:
        v = [float(s) for s in t.split(',') if s.strip()]
        if len(v) >= 7:
            flip = abs(v[3]) > 0.5
    if flip is True:
        return True, 0.0
    if flip is False:
        return False, REVERSE_Z_OFFSET if reverse else 0.0
    if meta.get('ContactDirection') == 'ZPositive':
        return True, 0.0
    if meta.get('ContactDirection') == 'ZNegative':
        return False, 0.0
    return side == 'L', 0.0


# ---------------------------------------------------------------- 刃先検出

def window_slopes(x, z, w):
    xi, zi = x - x[0], z - z[0]
    c = lambda a: np.concatenate([[0.0], np.cumsum(a)])
    Sx, Sz, Sxx, Sxz = c(xi), c(zi), c(xi * xi), c(xi * zi)
    m = len(x) - w
    sx, sz = Sx[w:w + m] - Sx[:m], Sz[w:w + m] - Sz[:m]
    sxx, sxz = Sxx[w:w + m] - Sxx[:m], Sxz[w:w + m] - Sxz[:m]
    d = w * sxx - sx * sx
    with np.errstate(divide='ignore', invalid='ignore'):
        s = np.where(d != 0, (w * sxz - sx * sz) / d, 0.0)
    return s


def detect_tip(x, z, window=0.01, angle_deg=40, min_drop=0.02):
    """峰側→刃先の測定で、触針が刃先から落ちる直前の角の X（hasaki-danmen.html と同じ判定）"""
    n = len(x)
    dx = (x[-1] - x[0]) / (n - 1)
    w = max(5, round(window / dx))
    s = window_slopes(x, z, w)
    if len(s) < 3 * w:
        return x[-1], False
    m6 = int(len(s) * 0.6)
    step = max(1, m6 // 2000)
    base = math.atan(np.median(s[:m6:step]))
    thr = math.radians(angle_deg)
    dev = np.abs(np.arctan(s) - base)
    look = max(w, round(0.1 / dx))
    tb = math.tan(base)
    L = len(s) - w
    i = np.arange(L)
    big = (dev[i] > thr) & (dev[np.minimum(i + (w >> 1), len(s) - 1)] > thr) & (dev[np.minimum(i + w, len(s) - 1)] > thr)
    j = np.minimum(i + look, n - 1)
    dropped = np.abs(z[j] - (z[i] + tb * (x[j] - x[i]))) > min_drop
    hits = np.nonzero(big & dropped)[0]
    if not len(hits):
        return x[-1], False
    hit = hits[0]
    a, b = max(0, hit - 2 * w), min(n - 1, hit + 2 * w)
    ux, uz = x[b] - x[a], z[b] - z[a]
    ln = math.hypot(ux, uz) or 1.0
    d = np.abs((x[a:b + 1] - x[a]) * uz - (z[a:b + 1] - z[a]) * ux) / ln
    return x[a + int(np.argmax(d))], True


# ---------------------------------------------------------------- 断面の合成と位置合わせ

def align_pair(fR, fL):
    """測定座標の上下間隔を保ったまま合成。刃先X は峰側にある方、先端の上下中点を原点に。"""
    x0 = min(fR['tip'], fL['tip'])
    h = lambda f, zz: (-zz if f['invert'] else zz) + f['offset']
    zs = lambda f: h(f, np.interp(x0, f['x'], f['z']))
    zc = (zs(fR) + zs(fL)) / 2
    out = {}
    for side, f in (('R', fR), ('L', fL)):
        u = f['x'] - x0
        keep = u <= 0
        ux, uz = u[keep], h(f, f['z'][keep]) - zc
        if len(ux) and ux[-1] < 0:
            ux, uz = np.append(ux, 0.0), np.append(uz, zs(f) - zc)
        out[side] = (ux, uz)
    return out


def rotate(p, ang):
    if not ang:
        return p
    x, z = p
    c, s = math.cos(ang), math.sin(ang)
    xr, zr = x * c - z * s, x * s + z * c
    o = np.argsort(xr, kind='stable')
    return xr[o], zr[o]


def interp_nan(p, u):
    x, z = p
    u = np.asarray(u, dtype=float)
    v = np.interp(u, x, z)
    return np.where((u < x[0]) | (u > x[-1]), np.nan, v)


def match_tilt(base, sec, d0, d1, N=1000):
    """sec を回転＋Z移動して base に合わせる（刃先から d0〜d1 mm で最小二乗）。(angle, dz, rms)"""
    u = -(d0 + (d1 - d0) * np.arange(N + 1) / N)
    us, vs = [], []
    for side in ('R', 'L'):
        v = interp_nan(base[side], u) - interp_nan(sec[side], u)
        ok = np.isfinite(v)
        us.append(u[ok]); vs.append(v[ok])
    us, vs = np.concatenate(us), np.concatenate(vs)
    ang = math.atan(np.polyfit(us, vs, 1)[0]) if len(us) > 3 else 0.0
    rs = {k: rotate(sec[k], ang) for k in ('R', 'L')}
    diffs = np.concatenate([interp_nan(base[k], u) - interp_nan(rs[k], u) for k in ('R', 'L')])
    diffs = diffs[np.isfinite(diffs)]
    dz = float(diffs.mean())
    rms = float(np.sqrt(((diffs - dz) ** 2).mean()))
    return ang, dz, rms


def shift(p, dz):
    return p[0], p[1] + dz


def at_dist(p, d):
    """刃先から距離 d [mm] の高さ（傾き補正で先端の端点がずれるので、5μm までの外れは端点の値）"""
    x, z = p
    d = np.atleast_1d(np.asarray(d, dtype=float))
    u = -d
    v = interp_nan(p, u)
    near = (u > x[-1]) & (u - x[-1] < 0.005)
    return np.where(near, z[-1], v)


def thickness(sec, d):
    return at_dist(sec['R'], d) - at_dist(sec['L'], d)


def fit_slope(p, d0, d1):
    x, z = p
    m = (x >= -d1) & (x < -d0)
    if m.sum() < 3:
        return np.nan
    return np.polyfit(x[m], z[m], 1)[0]


def included_angle(sec, d):
    if d <= 0:
        return np.nan
    return math.degrees(math.atan(fit_slope(sec['L'], 0, d)) - math.atan(fit_slope(sec['R'], 0, d)))


# ---------------------------------------------------------------- メイン

def find_file(folder, prefix, pos, side):
    pat = os.path.join(glob.escape(folder), f'{prefix}_{pos}_{side} *.txt')
    hits = sorted(glob.glob(pat))
    if not hits:
        hits = sorted(glob.glob(os.path.join(glob.escape(folder), f'{prefix}_{pos}_{side}*.txt')))
    return hits[-1] if hits else None


def load_side(path, side, log):
    x, z, meta = read_profile(path)
    inv, off = guess_z(side, meta)
    tip, found = detect_tip(x, z)
    log(f'    {side}: {os.path.basename(path)}  {len(x):,}点  刃先X={tip:.4f}{"" if found else "（未検出→末端）"}'
        f'  Z反転={inv}  {meta.get("DateTime", "")}')
    return {'x': x, 'z': z, 'meta': meta, 'invert': inv, 'offset': off, 'tip': tip, 'found': found}


def main():
    ap = argparse.ArgumentParser(description='刃先断面を研磨回ごとに重ねて比べる')
    ap.add_argument('config')
    ap.add_argument('--out')
    ap.add_argument('--match-from', type=float, default=18.0, help='位置合わせ区間の始め（刃先から mm）')
    ap.add_argument('--match-to', type=float, default=28.0, help='位置合わせ区間の終わり（刃先から mm）')
    ap.add_argument('--zoom', type=float, default=5.0, help='拡大図の範囲（刃先から mm）')
    ap.add_argument('--no-show', action='store_true')
    args = ap.parse_args()

    import matplotlib
    if args.no_show:
        matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams['font.family'] = ['Yu Gothic', 'Meiryo', 'MS Gothic', 'sans-serif']

    with open(args.config, encoding='utf-8') as f:
        cfg = json.load(f)
    name = cfg.get('name', 'danmen')
    out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.config)), f'{name}_danmen')
    os.makedirs(out, exist_ok=True)
    print(f'出力先: {out}')

    rows, summ = [], []
    colors = plt.get_cmap('tab10').colors
    for pos in cfg['positions']:
        print(f'== {pos}')
        secs = []
        for k, st in enumerate(cfg['sets']):
            pR = find_file(st['dir'], st['prefix'], pos, 'R')
            pL = find_file(st['dir'], st['prefix'], pos, 'L')
            if not pR or not pL:
                print(f'  {st["label"]}: ファイルが見つかりません（R={pR}, L={pL}）')
                continue
            print(f'  {st["label"]}')
            fR, fL = load_side(pR, 'R', print), load_side(pL, 'L', print)
            sec = align_pair(fR, fL)
            secs.append({'label': st['label'], 'ref': bool(st.get('reference')), 'sec0': sec,
                         'color': st.get('color') or colors[k % 10], 'style': st.get('style', '-'),
                         'tipgap': abs(fR['tip'] - fL['tip'])})
        if not secs:
            continue
        base = secs[0]
        base['sec'] = base['sec0']
        base['angle'], base['dz'], base['rms'] = 0.0, 0.0, 0.0
        for s in secs[1:]:
            ang, dz, rms = match_tilt(base['sec'], s['sec0'], args.match_from, args.match_to)
            s['sec'] = {k: shift(rotate(s['sec0'][k], ang), dz) for k in ('R', 'L')}
            s['angle'], s['dz'], s['rms'] = ang, dz, rms
            print(f'  合わせ {s["label"]}: 傾き {math.degrees(ang):+.4f}°  Z {dz * 1000:+.1f}μm  残差 {rms * 1000:.2f}μm')

        # 表
        for s in secs:
            for d in DISTANCES:
                t = float(thickness(s['sec'], d)[0])
                tb = float(thickness(base['sec'], d)[0])
                # 面ごとの削れ量 [μm]（正=削れた）: 右面は上側なので base−s、左面は下側なので s−base
                rR = (float(at_dist(base['sec']['R'], d)[0]) - float(at_dist(s['sec']['R'], d)[0])) * 1000
                rL = (float(at_dist(s['sec']['L'], d)[0]) - float(at_dist(base['sec']['L'], d)[0])) * 1000
                rows.append({'position': pos, 'set': s['label'], 'reference': s['ref'], 'dist_mm': d,
                             'thickness_mm': round(t, 5), 'angle_deg': round(included_angle(s['sec'], d), 3),
                             'diff_um': round((t - tb) * 1000, 2), 'removed_R_um': round(rR, 2),
                             'removed_L_um': round(rL, 2)})
            t0 = float(thickness(s['sec'], 0)[0])
            summ.append({'position': pos, 'set': s['label'], 'reference': s['ref'],
                         'tip_thickness_um': round(t0 * 1000, 1),
                         'tilt_deg': round(math.degrees(s['angle']), 4), 'dz_um': round(s['dz'] * 1000, 1),
                         'match_rms_um': round(s['rms'] * 1000, 2), 'tip_gap_RL_mm': round(s['tipgap'], 4)})

        # 断面図
        fig, axs = plt.subplots(1, 2, figsize=(16, 6), gridspec_kw={'width_ratios': [1, 1.3]})
        for ax, lim in ((axs[0], None), (axs[1], args.zoom)):
            for s in secs:
                for k in ('R', 'L'):
                    x, z = s['sec'][k]
                    if lim:
                        m = x >= -lim
                        x, z = x[m], z[m]
                    st = max(1, len(x) // 6000)
                    ax.plot(x[::st], z[::st], s['style'], color=s['color'], lw=1.2,
                            label=s['label'] if k == 'R' else None)
            ax.axvline(0, color='gray', lw=0.6)
            ax.axhline(0, color='gray', lw=0.6)
            ax.grid(alpha=0.3)
            ax.set_xlabel('刃先からの位置 [mm]（峰側が負）')
            ax.set_ylabel('高さ [mm]（上=右面, 下=左面）')
        axs[0].set_title(f'{name} {pos} 断面（全体）')
        axs[1].set_title(f'{name} {pos} 刃先付近 0〜{args.zoom:g} mm')
        axs[1].legend(loc='lower left', fontsize=9)
        fig.tight_layout()
        p = os.path.join(out, f'{name}_{pos}_section.png')
        fig.savefig(p, dpi=130)
        plt.close(fig)

        # 変化の図
        fig, axs = plt.subplots(2, 2, figsize=(15, 10))
        axs = axs.ravel()
        dd = np.linspace(0, args.zoom, 2001)
        tb = thickness(base['sec'], dd)
        dmax = min(float(-sx['sec'][k][0][0]) for sx in secs for k in ('R', 'L'))
        df = np.linspace(0, dmax, 3001)
        tbf = thickness(base['sec'], df)
        lo, hi = 0.0, 0.0
        for s in secs:
            t = thickness(s['sec'], dd)
            axs[0].plot(dd, t * 1000, s['style'], color=s['color'], label=s['label'])
            if s is base:
                continue
            tf = thickness(s['sec'], df)
            m = np.isfinite(tf - tbf)
            # 少しなめらかにする（0.05mm 移動平均）: 表面の傷・ゴミの針を抑えて傾向を見やすく
            k = 25
            sm = np.convolve(np.where(m, tf - tbf, 0), np.ones(k), 'same') / np.maximum(np.convolve(m, np.ones(k), 'same'), 1)
            axs[1].plot(df[m], sm[m] * 1000, s['style'], color=s['color'], label=s['label'])
            if not s['ref']:
                rR = (at_dist(base['sec']['R'], dd) - at_dist(s['sec']['R'], dd)) * 1000
                rL = (at_dist(s['sec']['L'], dd) - at_dist(base['sec']['L'], dd)) * 1000
                axs[2].plot(dd, rR, '-', color=s['color'], label=s['label'])
                axs[3].plot(dd, rL, '-', color=s['color'], label=s['label'])
                lo = min(lo, np.nanpercentile(rR, 1), np.nanpercentile(rL, 1))
                hi = max(hi, np.nanmax(rR), np.nanmax(rL))
        axs[0].set_ylabel('厚み [μm]')
        axs[0].set_title(f'{name} {pos} 厚み')
        axs[1].set_ylabel(f'厚みの差 [μm]（対 {base["label"]}）')
        axs[1].set_title('厚みの変化（全幅、負=薄くなった）')
        axs[1].set_ylim(-110, 15)
        axs[1].axvspan(args.match_from, args.match_to, color='gray', alpha=0.08, lw=0)
        axs[1].text(args.match_to, -105, '位置合わせ区間', ha='right', fontsize=8, color='gray')
        for ax, face in ((axs[2], '右面'), (axs[3], '左面')):
            ax.set_ylabel(f'削れ量 [μm]（対 {base["label"]}、正=削れた）')
            ax.set_title(f'{face}の削れ量')
            ax.set_ylim(lo - 3, hi + 3)  # 左右で同じ目盛にして比べやすく
        for ax in axs:
            ax.set_xlabel('刃先からの距離 [mm]')
            ax.grid(alpha=0.3)
            ax.axhline(0, color='gray', lw=0.6)
            ax.legend(fontsize=8, loc='lower right' if ax is axs[1] else 'best')
        fig.tight_layout()
        fig.savefig(os.path.join(out, f'{name}_{pos}_change.png'), dpi=130)
        plt.close(fig)

    pd.DataFrame(rows).to_csv(os.path.join(out, f'{name}_thickness.csv'), index=False, encoding='utf-8-sig')
    pd.DataFrame(summ).to_csv(os.path.join(out, f'{name}_summary.csv'), index=False, encoding='utf-8-sig')
    print('完了')


if __name__ == '__main__':
    main()
