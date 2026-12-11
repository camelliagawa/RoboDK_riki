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

依存: なし（標準ライブラリのみ。RoboDK の Python からも使えるように numpy を使わない）
"""

import argparse
import math
import os
import re
import sys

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

def _mm(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _mv(a, v):
    return [sum(a[i][k] * v[k] for k in range(3)) for i in range(3)]


def _t(a):
    return [[a[j][i] for j in range(3)] for i in range(3)]


def _sub(a, b):
    return [a[i] - b[i] for i in range(3)]


def _norm(v):
    return math.sqrt(sum(x * x for x in v))


def _rx(a):
    c, s = math.cos(a), math.sin(a)
    return [[1, 0, 0], [0, c, -s], [0, s, c]]


def _ry(a):
    c, s = math.cos(a), math.sin(a)
    return [[c, 0, s], [0, 1, 0], [-s, 0, c]]


def _rz(a):
    c, s = math.cos(a), math.sin(a)
    return [[c, -s, 0], [s, c, 0], [0, 0, 1]]


def wpr_to_mat(w, p, r):
    return _mm(_mm(_rz(math.radians(r)), _ry(math.radians(p))), _rx(math.radians(w)))


def mat_to_wpr(m):
    p = math.degrees(math.atan2(-m[2][0], math.hypot(m[0][0], m[1][0])))
    w = math.degrees(math.atan2(m[2][1], m[2][2]))
    r = math.degrees(math.atan2(m[1][0], m[0][0]))
    return w, p, r


def tool_point(pt):
    """LS の点 [x,y,z,w,p,r] の、ツール座標で見た UF9 原点（＝曲線点）。q = Rᵀ(−p)"""
    return _mv(_t(wpr_to_mat(*pt[3:])), [-pt[0], -pt[1], -pt[2]])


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
    q = [tool_point(pts[n]) for n in tips]
    tilt = []
    for k, n in enumerate(tips):
        a, b = max(k - 1, 0), min(k + 1, len(tips) - 1)
        v = _mv(wpr_to_mat(*pts[n][3:]), _sub(q[b], q[a]))   # 刃線の向き（UF9）
        if v[0] < 0:
            v = [-x for x in v]
        tilt.append(math.degrees(math.atan2(v[2], v[0])))     # Y 軸まわりの傾き（UF9 の X から）
    # UF9 自体が Kenma に対して Ry(P) 回っているので、Kenma 基準の傾き＝tilt − P
    # 点を Ry(b) で回すと傾きは b だけ減る → b = tilt − P で Kenma 基準 0
    per_stroke = [x - frame_p for x in tilt]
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


def _point_stroke(moves, strokes):
    """各点がどのストロークに属するか（stroke_angles の角度の割り当てと同じ規則）。"""
    order = [n for (_, n, _, _) in moves]
    idx_of = {n: k for k, s in enumerate(strokes) for n in s}
    out, last_k = {}, 0
    for i, n in enumerate(order):
        if n in idx_of:
            last_k = idx_of[n]
            out[n] = last_k
        else:
            nxt = order[i + 1] if i + 1 < len(order) else None
            out[n] = idx_of[nxt] if nxt in idx_of else last_k
    return out


def push_profile(pts, strokes, push):
    """ストロークごとの追加押し込み [mm]（＋＝深く）。
    push は刃長を n 等分した区間の中心（(i+0.5)/n）での値（アゴ→切先）で、間は直線、外側は端の値のまま。
    位置は刃先点の刃長方向の距離（1本目＝0、最後＝1）。荷重の n 区間（時間で n 等分）と対応させる。"""
    tips = [s[-1] for s in strokes]
    if not push or not any(push):
        return [0.0] * len(tips)
    n = len(push)
    if n == 1:
        return [push[0]] * len(tips)
    fr = [(i + 0.5) / n for i in range(n)]
    q0 = tool_point(pts[tips[0]])
    dist = [_norm(_sub(tool_point(pts[k]), q0)) for k in tips]
    L = max(dist) or 1.0
    out = []
    for d in dist:
        f = d / L
        if f <= fr[0]:
            out.append(push[0]); continue
        if f >= fr[-1]:
            out.append(push[-1]); continue
        i = min(int((f - fr[0]) * n), n - 2)
        u = (f - fr[i]) / (fr[i + 1] - fr[i])
        out.append(push[i] * (1 - u) + push[i + 1] * u)
    return out


def fix_file(path, out_dir, offset_deg, push5=None):
    """push5: 刃長を n 等分した区間の中心での追加押し込み [mm]（＋＝深く。アゴ→切先、個数は自由）。None/全0 で変更なし。
    押し込みは姿勢を変えない平行移動で、向きは UF9 の −Z（2026-12-11、δ を深くした LS の差分で確認）。"""
    text, head, pos, moves, uf, pts = read_ls(path)
    frame_p = uf.get(5, 0.0)
    angle, tilt, per_stroke, strokes = stroke_angles(moves, pts, frame_p)
    angle = {n: a + offset_deg for n, a in angle.items()}
    push5 = list(push5) if push5 else [0.0]
    push = push_profile(pts, strokes, push5)
    kof = _point_stroke(moves, strokes)
    dz = {n: -push[k] for n, k in kof.items()}
    if max(abs(a) for a in angle.values()) > WARN_DEG:
        raise ValueError('補正角が %.1f° を超えています。LS の内容を確認してください' % WARN_DEG)

    new_pts, rot_pts = {}, {}

    def repl(m):
        n = int(m.group(2))
        if n not in angle:
            return m.group(0)
        g = _ry(math.radians(angle[n]))
        x, y, z, w, p, r = [float(m.group(i)) for i in (4, 7, 10, 13, 16, 19)]
        pn = _mv(g, [x, y, z])
        pn[2] += dz.get(n, 0.0)
        wn, pn_, rn = mat_to_wpr(_mm(g, wpr_to_mat(w, p, r)))
        rot_pts[n] = [pn[0], pn[1], pn[2] - dz.get(n, 0.0), wn, pn_, rn]   # 回転だけ（検算用）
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
    # 傾きの検算は回転だけの点で行う（追加押し込みは姿勢を変えない平行移動なので、各ストロークの刃線は平行のまま）
    pts_rot = dict(pts); pts_rot.update(rot_pts)
    _, tilt2, _, _ = stroke_angles(moves, pts_rot, 0.0)
    pts2 = dict(pts); pts2.update(new_pts)
    tips = [s[-1] for s in strokes]
    # 押し込みのずれ：追加押し込み分を差し引いた残り（回転だけなら 0）
    dq = 0.0
    for k, n in enumerate(tips):
        g = wpr_to_mat(*pts2[n][3:])
        want = [a + b for a, b in zip(tool_point(pts[n]), _mv(_t(g), [0.0, 0.0, push[k]]))]
        dq = max(dq, _norm(_sub(want, tool_point(pts2[n]))))
    q_heel, q_tip = tool_point(pts2[tips[0]]), tool_point(pts2[tips[-1]])
    resid = [x - frame_p + offset_deg for x in tilt2]

    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, os.path.basename(path))
    with open(out_path, 'wb') as f:
        f.write((head + '/POS' + new_pos).encode('latin-1'))
    return dict(path=out_path, frame_p=frame_p, uf=uf, n=len(strokes), tilt=tilt,
                angle=[x + offset_deg for x in per_stroke], resid=resid, dq=dq, npts=len(new_pts),
                q_heel=q_heel, q_tip=q_tip, offset=offset_deg, push=push, push5=push5)


def summary(r):
    """fix_file の結果を人が読む文にする。"""
    t, fp, uf = r['tilt'], r['frame_p'], r['uf']
    return '\n'.join([
        '%s : ストローク %d 本 / 書き換えた点 %d' % (os.path.basename(r['path']), r['n'], r['npts']),
        '  UFRAME[9] = (%s)' % ', '.join('%.3f' % uf.get(i, float('nan')) for i in range(1, 7)),
        '  補正前の傾き（アゴ→切先）: %+.2f … %+.2f … %+.2f°（P %.3f° も含めて打ち消し）'
        % (t[0] - fp, t[len(t) // 2] - fp, t[-1] - fp, fp),
        '  各ストロークの回転角: %+.2f … %+.2f° / 補正後の誤差 最大 %.3f°（残した傾き %+.2f°）'
        % (min(r['angle']), max(r['angle']), max(abs(x) for x in r['resid']), r['offset']),
        '  包丁位置（LS 逆算 q のツールX）: アゴ %+.2f / 切先 %+.2f mm（押し込みのずれ %.4f mm）'
        % (r['q_heel'][0], r['q_tip'][0], r['dq']),
    ] + ([
        '  追加押し込み（アゴ→切先 %d 区間）: %s mm' % (len(r['push5']), ' / '.join('%+.2f' % x for x in r['push5'])),
    ] if any(r.get('push5') or []) else []))


def main(argv=None):
    ap = argparse.ArgumentParser(description='LS のストロークごとに砥石の幅方向の傾きを補正する')
    ap.add_argument('ls', nargs='+', help='HaR.LS / HaL.LS')
    ap.add_argument('--out', default=None, help='出力フォルダ（既定: 入力と同じフォルダの tilt_fixed）')
    ap.add_argument('--offset-r', type=float, default=0.0, help='右面に残す傾き [deg]（P と同じ向き）')
    ap.add_argument('--offset-l', type=float, default=0.0, help='左面に残す傾き [deg]（P と同じ向き）')
    ap.add_argument('--push-r', type=float, nargs='+', default=None, metavar='MM',
                    help='右面 追加押し込み（刃長を n 等分した区間ごと、アゴ→切先）[mm]（＋＝深く）')
    ap.add_argument('--push-l', type=float, nargs='+', default=None, metavar='MM', help='左面 同上')
    a = ap.parse_args(argv)
    ok = True
    for path in a.ls:
        name = os.path.basename(path).upper()
        off = a.offset_l if 'HAL' in name else a.offset_r if 'HAR' in name else 0.0
        out_dir = a.out or os.path.join(os.path.dirname(os.path.abspath(path)), 'tilt_fixed')
        try:
            p5 = a.push_l if 'HAL' in name else a.push_r if 'HAR' in name else None
            r = fix_file(path, out_dir, off, p5)
        except Exception as e:      # noqa: BLE001  1ファイルの失敗で他を止めない
            print('[NG] %s : %s' % (path, e))
            ok = False
            continue
        print('[OK] %s → %s' % (os.path.basename(path), r['path']))
        print(summary(r))
    print('\n転送するのは tilt_fixed の HaR.LS / HaL.LS です（kenma.LS はそのまま）。')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
