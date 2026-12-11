# -*- coding: utf-8 -*-
"""
LS のストロークごとに「砥石の幅方向の傾き」を補正するツール（カドの片当たり対策）

なぜ必要か :
  刃の輪郭は切先に向かって曲がっているので、砥石の座標（UF9）で見た刃線の向きは
  ストロークごとに違う。砥石の幅方向（UF9 の X 軸）に対する傾き（Y 軸まわり）は、
  2026-12-11 の LS でアゴ約 0.2° → 切先約 1.8°（右と左で逆向き）だった。
  参照系の回転 P（Kenma-R / Kenma-L）は全ストロークを同じ角度だけ回すので、
  どの値でもアゴか切先のどちらかが砥石のカドに当たる。
  このツールは各ストロークを接触点（UF9 原点）まわりに、そのストロークに必要な角度だけ回して、
  全ストロークで刃線を砥石の幅方向と平行にする。

何が変わる/変わらない :
  ・変わる : /POS の直交座標点の X,Y,Z,W,P,R（UF9 の Y 軸まわりに回すだけ。数値は小さい）
  ・変わらない : 接触点の位置（＝押し込み量・δ）、動作行、速度、関節形式の点（J P[1] など）、UFRAME/UTOOL
  ・UFRAME の P（Kenma-R / Kenma-L の回転）は読み取って打ち消す。P が何度でも結果は同じになる。
    なので P は 0 に戻しておくのがおすすめ（どこで傾けているか分かりやすいように）。

使い方 :
  ・ls_tilt_fix.bat に HaR.LS と HaL.LS をドラッグアンドドロップする
    （または  python ls_tilt_fix.py HaR.LS HaL.LS ）
  ・入力と同じフォルダの tilt_fixed\\ に同じ名前で書き出す。元のファイルは書き換えない。
  ・転送するのは tilt_fixed\\ の HaR.LS / HaL.LS（kenma.LS はそのまま使う）。
  ・微調整したいときは --offset-r / --offset-l [deg] で、補正後の傾きをわざと残せる
    （符号は参照系の P と同じ向き。＋で当たりが包丁の切先側へ寄る）。

注意 :
  ・RoboDK の LS 出力を直接読む前提（/POS の書式・L 行の速度で研磨区間を判定する）
  ・研磨区間＝速度が FAST_MM_S 未満の L 行。各ストロークの最後の低速点を刃先点として、
    その並びから刃線の向きを求める。
  ・接触点が UF9 原点（Kenma point）にある前提（handoff §0.3「曲線点＝Kenma point」）。

依存: numpy
"""

import argparse
import math
import os
import re
import sys

import numpy as np

FAST_MM_S = 1000          # これ以上の速度の L 行は早送り（接近・後退・移動）とみなす
WARN_DEG = 5.0            # これを超える補正角は異常として止める

POS_RE = re.compile(
    r'(P\[(\d+)\]\{\s*GP1:[^}]*?'
    r'X =)(\s*)([-\d.]+)(\s*mm,\s*Y =)(\s*)([-\d.]+)(\s*mm,\s*Z =)(\s*)([-\d.]+)'
    r'(\s*mm,\s*W =)(\s*)([-\d.]+)(\s*deg,\s*P =)(\s*)([-\d.]+)(\s*deg,\s*R =)(\s*)([-\d.]+)',
    re.S)
MOVE_RE = re.compile(r'^\s*\d+:\s*([JL])\s+P\[(\d+)\]\s+(\d+)(%|mm/sec)', re.M)
UF_RE = re.compile(r'PR\[9,(\d)\]=([-\d.]+)\s*;')


# ---------- 回転（Fanuc: R = Rz(R)·Ry(P)·Rx(W)）----------

def _rx(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def _ry(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def _rz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def wpr_to_mat(w, p, r):
    return _rz(math.radians(r)) @ _ry(math.radians(p)) @ _rx(math.radians(w))


def mat_to_wpr(m):
    p = math.degrees(math.atan2(-m[2, 0], math.hypot(m[0, 0], m[1, 0])))
    w = math.degrees(math.atan2(m[2, 1], m[2, 2]))
    r = math.degrees(math.atan2(m[1, 0], m[0, 0]))
    return w, p, r


# ---------- LS の読み取り ----------

def read_ls(path):
    with open(path, 'rb') as f:
        text = f.read().decode('latin-1')      # バイトをそのまま保つ（コメントの SJIS も壊さない）
    head, sep, pos = text.partition('/POS')
    if not sep:
        raise ValueError('/POS が見つかりません: %s' % path)
    moves = [(m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)) for m in MOVE_RE.finditer(head)]
    uf = {int(k): float(v) for k, v in UF_RE.findall(head.split('UFRAME[9]')[0])}
    pts = {}
    for m in POS_RE.finditer(pos):
        vals = [float(m.group(i)) for i in (4, 7, 10, 13, 16, 19)]
        pts[int(m.group(2))] = vals
    return text, head, pos, moves, uf, pts


def stroke_angles(moves, pts, frame_p):
    """各点に割り当てる回転角 [deg] と、ストロークごとの傾きを返す。"""
    order = [n for (_, n, _, _) in moves]
    slow = {n for (kind, n, v, unit) in moves if kind == 'L' and unit == 'mm/sec' and v < FAST_MM_S}
    # ストローク＝連続した低速点のまとまり
    strokes, cur = [], []
    for n in order:
        if n in slow:
            cur.append(n)
        elif cur:
            strokes.append(cur); cur = []
    if cur:
        strokes.append(cur)
    if len(strokes) < 3:
        raise ValueError('研磨ストロークが %d 本しか見つかりません' % len(strokes))
    tips = [s[-1] for s in strokes]
    for n in tips:
        if n not in pts:
            raise ValueError('刃先点 P[%d] が直交座標ではありません' % n)
    # 刃先点のツール座標（曲線点＝UF9 原点 → q = Rᵀ(−p)）
    q = np.array([wpr_to_mat(*pts[n][3:]).T @ (-np.array(pts[n][:3])) for n in tips])
    tilt = []
    for k, n in enumerate(tips):
        a, b = max(k - 1, 0), min(k + 1, len(tips) - 1)
        t = q[b] - q[a]
        v = wpr_to_mat(*pts[n][3:]) @ (t / np.linalg.norm(t))   # 刃線の向き（UF9）
        if v[0] < 0:
            v = -v
        tilt.append(math.degrees(math.atan2(v[2], v[0])))     # Y 軸まわりの傾き（UF9 の X から）
    tilt = np.array(tilt)
    # UF9 自体が Kenma に対して Ry(P) 回っているので、Kenma 基準の傾き＝tilt − P
    # 点を Ry(b) で回すと傾きは b だけ減る → b = tilt − P で Kenma 基準 0
    per_stroke = tilt - frame_p
    # 各点の角度：低速点はそのストローク、早送り点は直前のストローク（後退）／
    # 次の低速点の直前の1点（接近）は次のストローク、最初のストローク前は1本目
    idx_of = {}
    for k, s in enumerate(strokes):
        for n in s:
            idx_of[n] = k
    angle = {}
    last_k = 0
    for i, n in enumerate(order):
        if n in idx_of:
            last_k = idx_of[n]
            angle[n] = per_stroke[last_k]
        else:
            nxt = order[i + 1] if i + 1 < len(order) else None
            k = idx_of[nxt] if nxt in idx_of else last_k
            angle[n] = per_stroke[k]
    return angle, tilt, per_stroke, strokes


# ---------- 書き換え ----------

def _fmt(old_space, old_num, val):
    width = len(old_space) + len(old_num)
    return ('%.3f' % val).rjust(width)


def fix_file(path, out_dir, offset_deg):
    text, head, pos, moves, uf, pts = read_ls(path)
    frame_p = uf.get(5, 0.0)
    angle, tilt, per_stroke, strokes = stroke_angles(moves, pts, frame_p)
    angle = {n: a + offset_deg for n, a in angle.items()}
    if max(abs(a) for a in angle.values()) > WARN_DEG:
        raise ValueError('補正角が %.1f° を超えています。LS の内容を確認してください' % WARN_DEG)

    new_pts = {}

    def repl(m):
        n = int(m.group(2))
        if n not in angle:
            return m.group(0)
        g = _ry(math.radians(angle[n]))
        x, y, z, w, p, r = [float(m.group(i)) for i in (4, 7, 10, 13, 16, 19)]
        pn = g @ np.array([x, y, z])
        wn, pn_, rn = mat_to_wpr(g @ wpr_to_mat(w, p, r))
        new_pts[n] = [pn[0], pn[1], pn[2], wn, pn_, rn]
        vals = new_pts[n]
        out = [m.group(1)]
        for k, (sp_i, num_i, tail_i) in enumerate(((3, 4, 5), (6, 7, 8), (9, 10, 11),
                                                   (12, 13, 14), (15, 16, 17), (18, 19, None))):
            out.append(_fmt(m.group(sp_i), m.group(num_i), vals[k]))
            if tail_i:
                out.append(m.group(tail_i))
        return ''.join(out)

    new_pos = POS_RE.sub(repl, pos)

    # 検算：刃先点のツール座標（＝押し込み位置）が変わっていないこと、補正後の傾き
    pts2 = dict(pts); pts2.update(new_pts)
    _, tilt2, _, _ = stroke_angles(moves, pts2, 0.0)
    tips = [s[-1] for s in strokes]
    dq = max(np.linalg.norm(wpr_to_mat(*pts[n][3:]).T @ (-np.array(pts[n][:3]))
                            - wpr_to_mat(*pts2[n][3:]).T @ (-np.array(pts2[n][:3]))) for n in tips)
    resid = tilt2 - frame_p

    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, os.path.basename(path))
    with open(out_path, 'wb') as f:
        f.write((head + '/POS' + new_pos).encode('latin-1'))
    return dict(path=out_path, frame_p=frame_p, n=len(strokes), tilt=tilt, angle=per_stroke + offset_deg,
                resid=resid + offset_deg, dq=dq, npts=len(new_pts))


def main(argv=None):
    ap = argparse.ArgumentParser(description='LS のストロークごとに砥石の幅方向の傾きを補正する')
    ap.add_argument('ls', nargs='+', help='HaR.LS / HaL.LS')
    ap.add_argument('--out', default=None, help='出力フォルダ（既定: 入力と同じフォルダの tilt_fixed）')
    ap.add_argument('--offset-r', type=float, default=0.0, help='右面に残す傾き [deg]（P と同じ向き）')
    ap.add_argument('--offset-l', type=float, default=0.0, help='左面に残す傾き [deg]（P と同じ向き）')
    a = ap.parse_args(argv)
    ok = True
    for path in a.ls:
        name = os.path.basename(path).upper()
        off = a.offset_l if 'HAL' in name else a.offset_r if 'HAR' in name else 0.0
        out_dir = a.out or os.path.join(os.path.dirname(os.path.abspath(path)), 'tilt_fixed')
        try:
            r = fix_file(path, out_dir, off)
        except Exception as e:      # noqa: BLE001  1ファイルの失敗で他を止めない
            print('[NG] %s : %s' % (path, e))
            ok = False
            continue
        t = r['tilt']
        print('[OK] %s → %s' % (os.path.basename(path), r['path']))
        print('     ストローク %d 本 / 書き換えた点 %d / UFRAME の P %.3f° を打ち消し' % (r['n'], r['npts'], r['frame_p']))
        print('     補正前の傾き（Kenma 基準, アゴ→切先）: %+.2f … %+.2f … %+.2f°'
              % (t[0] - r['frame_p'], t[len(t) // 2] - r['frame_p'], t[-1] - r['frame_p']))
        print('     各ストロークの回転角: %+.2f … %+.2f°' % (r['angle'].min(), r['angle'].max()))
        print('     補正後の傾きの誤差: 最大 %.3f°（わざと残した傾き %+.2f°）/ 押し込み位置のずれ 最大 %.4f mm'
              % (np.abs(r['resid']).max(), off, r['dq']))
    print('\n転送するのは tilt_fixed の HaR.LS / HaL.LS です（kenma.LS はそのまま）。')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
