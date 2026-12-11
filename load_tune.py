# -*- coding: utf-8 -*-
"""
力のログから「アゴ→切先 n 区間（既定 10）の荷重」を出し、目標荷重にそろえる次の追加押し込みを計算する。

・右面（HaR）→ 左面（HaL）の順に研磨したログを前提にする（kenma.LS の順）。
・air.csv を時刻で合わせて差し引いた |F| を使う。
・各面の接触区間（差し引き後の |F| が CONTACT_N を超えている範囲）を、間のいちばん長い非接触で右/左に分け、
  それぞれ時間で n 等分する（区間1＝アゴ側 … 区間n＝切先側）。区間の値は上位30%の平均（押し付けているときの値）。
・次の追加押し込み = 今の値 + (目標 − 実測) / 剛性 。1回の変化は MAX_STEP_MM まで。
  剛性 [N/mm] は 2026-12-11 の試行からの見積もり（切先ほど包丁がしなるので小さい）。

使い方（コマンドライン）:
  python load_tune.py force_log.csv air.csv --target 7 --push-r 0 0 0 0 0 0 0 0 0 0 --push-l ...
送信マクロ（robodk_send_tiltfix.py）の設定画面の［ログから計算］ボタンからも使う。

依存: なし（標準ライブラリのみ）
"""

import argparse
import bisect
import csv
import math
import sys

CONTACT_N = 1.5           # これを超えたら接触とみなす [N]（非接触でも air との差で ~1 N 出ることがある）
MIN_GAP_S = 2             # 1秒ごとの判定で、これ以下の秒数差のすき間は同じ面の続きとみなす（＝1秒の抜けまで）
MIN_FACE_S = 30           # 1面の研磨とみなす最短の接触時間 [s]
TOP_FRAC = 0.3            # 区間の値＝上位この割合の平均
MAX_STEP_MM = 1.0         # 1回で動かす量の上限 [mm]（引継書: 一度に 0.5〜1mm まで）
# 区間1〜5（アゴ→切先）の剛性の見積もり [N/mm]。
# 2026-12-11 に追加押し込みを入れた前後（154655 → 160549）の 荷重差 ÷ 押し込み差 から（隣の区間の影響も込み）:
#   右: 5.7/14/9.8/7.6/5.8/3.6/4.0/4.7（切先2区間は変化が小さく不明）→ 5区間 8/8.5/5/4.5/4
#   左: 9.8/8.7/12/8/5.0/3.4/2.6/2.0/1.4/1.0 → 5区間 9/10/4.2/2.3/1.2（切先ほどしなる）
STIFF = {
    'HaR': (8.0, 8.5, 5.0, 4.5, 4.0),
    'HaL': (9.0, 10.0, 4.2, 2.3, 1.2),
}


def read_force(path):
    t, f = [], []
    with open(path, encoding='utf-8-sig', newline='') as fp:
        for row in csv.DictReader(fp):
            try:
                t.append(float(row['t_s']))
                f.append((float(row['fx_N']), float(row['fy_N']), float(row['fz_N'])))
            except (KeyError, ValueError, TypeError):
                continue
    if len(t) < 10:
        raise ValueError('力のデータが読めません: %s' % path)
    return t, f


def _interp(ta, fa, x):
    i = bisect.bisect_left(ta, x)
    if i <= 0:
        return fa[0]
    if i >= len(ta):
        return fa[-1]
    t0, t1 = ta[i - 1], ta[i]
    u = (x - t0) / (t1 - t0) if t1 > t0 else 0.0
    return tuple(a + (b - a) * u for a, b in zip(fa[i - 1], fa[i]))


def net_force(log_path, air_path):
    t, f = read_force(log_path)
    ta, fa = read_force(air_path)
    m = []
    for x, v in zip(t, f):
        a = _interp(ta, fa, x)
        m.append(math.sqrt(sum((v[k] - a[k]) ** 2 for k in range(3))))
    return t, m


def split_faces(t, m):
    """右面・左面の接触区間 (start, end) を返す。
    1秒ごとの最大値が CONTACT_N を超える秒をつなぎ（MIN_GAP_S 未満のすき間は埋める）、長い2つを右・左とする。
    面の切り替えや戻りの関節移動でも air とのずれで数秒だけ数 N 出ることがあるので、短い塊は捨てる。"""
    t0, t1 = t[0], t[-1]
    nb = int(t1 - t0) + 1
    mx = [0.0] * nb
    for x, tt in zip(m, t):
        k = int(tt - t0)
        if x > mx[k]:
            mx[k] = x
    runs, cur = [], None
    for k, v in enumerate(mx):
        if v > CONTACT_N:
            if cur and k - cur[1] <= MIN_GAP_S:
                cur[1] = k
            else:
                cur = [k, k]
                runs.append(cur)
    runs = sorted(sorted(runs, key=lambda r: r[1] - r[0], reverse=True)[:2])
    if len(runs) < 2 or min(r[1] - r[0] for r in runs) < MIN_FACE_S:
        raise ValueError('右面・左面の研磨区間が見つかりません（%d 秒以上の接触が2つ必要）' % MIN_FACE_S)
    spans = [[t0 + r[0], t0 + r[1] + 1.0] for r in runs]
    # 両面は同じストローク数・同じ速度なので研磨時間はほぼ同じ。片方が短いのは、端（アゴか切先）が
    # 接触の判定に届いていないため → 長い方の時間にそろえ、荷重の低い側の端へ延ばす。
    D = max(e - s0 for s0, e in spans)
    for sp in spans:
        short = D - (sp[1] - sp[0])
        if short > 0.5:
            head = _mean_between(t, m, sp[0], sp[0] + 5.0)
            tail = _mean_between(t, m, sp[1] - 5.0, sp[1])
            if head <= tail:
                sp[0] -= short
            else:
                sp[1] += short
    return tuple(spans[0]), tuple(spans[1])


def _mean_between(t, m, a, b):
    v = [x for x, tt in zip(m, t) if a <= tt < b]
    return sum(v) / len(v) if v else 0.0


def section_loads(t, m, span, n=5):
    s0, s1 = span
    out = []
    for k in range(n):
        a = s0 + (s1 - s0) * k / n
        b = s0 + (s1 - s0) * (k + 1) / n
        v = sorted(x for x, tt in zip(m, t) if a <= tt < b)
        if not v:
            out.append(float('nan'))
            continue
        top = v[int(len(v) * (1 - TOP_FRAC)):]
        out.append(sum(top) / len(top))
    return out


N_SECT = 10               # 既定の区間数（30 ストロークなら1区間 3 本）


def stiff_for(name, n):
    """5区間の剛性見積もりを n 区間に直線で伸ばす。"""
    k5 = STIFF[name]
    out = []
    for i in range(n):
        f = (i + 0.5) / n * 5 - 0.5
        j = min(max(int(f), 0), 3)
        u = min(max(f - j, 0.0), 1.0)
        out.append(k5[j] * (1 - u) + k5[j + 1] * u)
    return out


def next_push(loads, push_now, target, stiff, max_step=MAX_STEP_MM):
    out = []
    for L, p, k in zip(loads, push_now, stiff):
        if L != L:     # nan
            out.append(p)
            continue
        d = (target - L) / k
        d = max(-max_step, min(max_step, d))
        out.append(round(p + d, 2))
    return out


def analyze(log_path, air_path, target, push_r=None, push_l=None):
    t, m = net_force(log_path, air_path)
    span_r, span_l = split_faces(t, m)
    res = {'span': {'HaR': span_r, 'HaL': span_l}, 'target': target, 'loads': {}, 'now': {}, 'next': {}}
    for name, span, now in (('HaR', span_r, push_r), ('HaL', span_l, push_l)):
        now = list(now) if now else [0.0] * N_SECT
        loads = section_loads(t, m, span, len(now))
        res['loads'][name] = loads
        res['now'][name] = now
        res['next'][name] = next_push(loads, now, target, stiff_for(name, len(now)))
    return res


def report(res):
    lines = ['目標 %.1f N（区間1＝アゴ側 … 切先側）' % res['target']]
    for name, face in (('HaR', '右面'), ('HaL', '左面')):
        s = res['span'][name]
        lines += [
            '%s %s（%.0f〜%.0f s）' % (face, name, s[0], s[1]),
            '  荷重 [N]        : ' + ' / '.join('%5.1f' % x for x in res['loads'][name]),
            '  今の押し込み [mm]: ' + ' / '.join('%+5.2f' % x for x in res['now'][name]),
            '  次の押し込み [mm]: ' + ' / '.join('%+5.2f' % x for x in res['next'][name]),
        ]
    lines.append('（1回の変化は %.1f mm まで。剛性の見積もりは右 %s / 左 %s N/mm）'
                 % (MAX_STEP_MM, '/'.join('%g' % x for x in STIFF['HaR']), '/'.join('%g' % x for x in STIFF['HaL'])))
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description='力のログから次の追加押し込み（区間ごと）を計算する')
    ap.add_argument('log')
    ap.add_argument('air')
    ap.add_argument('--target', type=float, default=7.0, help='目標荷重 [N]')
    ap.add_argument('--push-r', type=float, nargs='+', default=None, metavar='MM', help='今の右面の追加押し込み（区間ごと）')
    ap.add_argument('--push-l', type=float, nargs='+', default=None, metavar='MM', help='今の左面の追加押し込み（区間ごと）')
    a = ap.parse_args(argv)
    print(report(analyze(a.log, a.air, a.target, a.push_r, a.push_l)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
