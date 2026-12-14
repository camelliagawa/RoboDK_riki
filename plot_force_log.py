# -*- coding: utf-8 -*-
"""
force_log_*.csv から 力/モーメントの時系列グラフを生成するツール。

使い方:
  python plot_force_log.py                     # 最新の force_log_*.csv を自動で開く
  python plot_force_log.py force_log_xxx.csv   # 指定ファイル
  python plot_force_log.py force_log_xxx.csv air.csv  # 研磨ログ＋空運転（順不同）
  python plot_force_log.py --no-show           # 画面表示せず PNG 保存のみ
  python plot_force_log.py --contact 3.0       # |F|>=3N の区間を加工区間として薄く塗る
  python plot_force_log.py --cut 110 123       # 途中の区間を削除（空運転があれば反転・退避は自動削除）

出力: 同じ場所に <csvと同名>.png を保存し、画面にも表示する。
依存: matplotlib（pip install matplotlib）。numpy 等は不要。
"""

import math
import os
import re
import sys
import csv
import time
import glob
import bisect
import json
import argparse

# 実行中のコードの版。機能を変えたら日付.通番を上げる。起動時に端末・ウィンドウ
# タイトル・操作パネルに表示され、「いま最新版で動いているか」を判別できるようにする。
APP_VERSION = '2026-12-14.1'

# 研磨の順番。kenma は HaR→HaL なので 'RL'（前半=右）。左先に変えたら 'LR'（--order でも指定可）。
# 以前は「生の重力|F|が高いブロック=右」で判定していたが、零点を取る姿勢(kenma P[1])で
# 高低が入れ替わり左右を取り違えるため、時間順で決める。
SIDE_ORDER = 'RL'
# サイド別の微調整（歯の形の相関）がこれ未満なら微調整せず、J6反転の時刻合わせのみで差し引く。
# （air の片側がほぼ平坦＝零点姿勢と同じ側だと、歯の形が無く相関で合わせられない）
PERSIDE_MIN_CORR = 0.3

# =====================================================================
#  グラフのデザイン設定（ここを編集すれば見た目を自由に変更できます）
#  ・コードを触りたくない場合は、同じフォルダに plot_config.json を置くと
#    同じキーで上書きできます（plot_config.example.json を参照）。
#  ・一部は実行時オプションでも変更できます（--title --xlim --ylim-force など）。
# =====================================================================
STYLE = {
    # --- 色（'#RRGGBB' か 色名）---
    'color_x': '#D55E00',      # X 成分（Fx / Mx）
    'color_y': '#009E73',      # Y 成分（Fy / My）
    'color_z': '#0072B2',      # Z 成分（Fz / Mz）
    'color_mag': '#222222',    # 合成値（|F| / |M|）の強調線
    'grid_color': '#CCCCCC',   # グリッド線
    'contact_color': '#F0C000',  # 加工区間の塗り
    'contact_alpha': 0.12,     # 加工区間の塗りの濃さ 0-1

    # --- 線の太さ ---
    'lw_component': 1.2,       # 成分線
    'lw_mag': 2.0,             # 合成値線
    'grid_lw': 0.6,            # グリッド線

    # --- 図のサイズ・解像度 ---
    'figsize_w': 11.0,
    'figsize_h': 7.0,
    'dpi': 120,                # PNG保存の解像度
    'font_family': None,       # 日本語ラベルにするなら 'Meiryo' 等（Windows）。Noneで既定

    # --- 文字（ラベル・凡例・タイトル）---
    'force_ylabel': 'Force [N]',
    'moment_ylabel': 'Moment [N*m]',
    'xlabel': 'Time [s]',
    'label_fx': 'Fx', 'label_fy': 'Fy', 'label_fz': 'Fz', 'label_fmag': '|F|',
    'label_mx': 'Mx', 'label_my': 'My', 'label_mz': 'Mz', 'label_mmag': '|M|',
    'title': None,             # None=自動生成。文字列を入れると固定タイトル
    'title_fontsize': 11,
    'legend_loc': 'upper right',
    'legend_fontsize': None,   # None=既定

    # --- 表示範囲（None=自動）---
    'xlim_min': None, 'xlim_max': None,
    'force_ylim_min': None, 'force_ylim_max': None,
    'moment_ylim_min': None, 'moment_ylim_max': None,

    # --- 最大点の注釈 ---
    'annotate_max': False,  # 最大点マーカー/注釈（既定OFF。パネルの Max pt でON可）
    'annotate_fontsize': 9,

    # --- 系列の表示ON/OFF（不要な線を消せる）---
    'show_fx': True, 'show_fy': True, 'show_fz': True, 'show_fmag': True,
    'show_mx': True, 'show_my': True, 'show_mz': True, 'show_mmag': True,

    # --- 各要素の表示ON/OFF ---
    'show_title': True,     # タイトル（キャプション）
    'show_legend': True,    # 凡例
    'show_xaxis': True,     # 横軸（目盛り＋ラベル）
    'show_yaxis': True,     # 縦軸（目盛り＋ラベル）
    'show_grid': True,      # グリッド線
    'show_shade': False,    # 加工区間の黄色塗り（既定OFF。パネルの Shade でON可）
    'force_xaxis': True,    # 力(上段)グラフにも Time[s] 目盛りを表示

    # --- 線種（'-'=実線, '--'=破線, ':'=点線, '-.'=一点鎖線）系列ごとに指定可 ---
    #  既定: X=破線 / Y=点線 / Z=一点鎖線 / 合成=実線（白黒でも成分を区別できる）
    'ls_fx': '--', 'ls_fy': ':', 'ls_fz': '-.', 'ls_fmag': '-',
    'ls_mx': '--', 'ls_my': ':', 'ls_mz': '-.', 'ls_mmag': '-',
}


def load_style(here):
    """STYLE を複製し、plot_config.json があればそのキーで上書きして返す。"""
    style = dict(STYLE)
    for base_dir in (here, os.getcwd()):
        p = os.path.join(base_dir, 'plot_config.json')
        if os.path.isfile(p):
            try:
                with open(p, 'r', encoding='utf-8') as f:
                    over = json.load(f)
                for k, v in over.items():
                    if k.startswith('_'):
                        continue   # "_"始まりはコメント扱い
                    if k in style:
                        style[k] = v
                    else:
                        print('（plot_config.json: 未知のキー「%s」は無視）' % k)
                print('デザイン設定を読み込みました:', p)
            except Exception as e:
                print('plot_config.json の読み込みに失敗（無視して既定を使用）:', e)
            break
    return style


def _csv_recency_key(path):
    """新しい順に並べる為のキー。ファイル名の日時 force_log_YYYYMMDD_HHMMSS を最優先し、
    名前に日時が無いものだけ更新時刻(mtime)で代用する。

    コピー・OneDrive同期・git チェックアウト等で mtime が書き換わっても、記録時刻どおりに
    最新を選べるようにする（mtime だけだと古いCSVが最新扱いになることがある）。
    戻り値: (日時があるか, 日時, mtime) のタプル。max() で最新が選ばれる。
    """
    m = re.search(r'(\d{8})_(\d{6})', os.path.basename(path))
    stamp = int(m.group(1) + m.group(2)) if m else 0
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = 0.0
    return (1 if m else 0, stamp, mtime)


def find_latest_csv(folder):
    """folder 内で最も新しい force_log_*.csv を返す。無ければ None。

    「最新」はファイル名に埋め込まれた記録日時で判定する（ショートカットから毎回、
    直近の記録が確実に開くようにするため）。日時が読めない名前は mtime で代用。
    """
    files = glob.glob(os.path.join(folder, 'force_log_*.csv'))
    if not files:
        return None
    return max(files, key=_csv_recency_key)


def _find_air_csv(dirs):
    """与えたフォルダ群から空運転CSV（air.csv / air.csv.csv）を探して返す。無ければ None。"""
    for base_dir in dirs:
        if not base_dir:
            continue
        for cand in ('air.csv', 'air.csv.csv'):
            p = os.path.join(base_dir, cand)
            if os.path.isfile(p):
                return p
    return None


def load_log(path):
    """CSV を読み、列名→float リストの dict を返す。"""
    cols = {k: [] for k in
            ('t_s', 'fx_N', 'fy_N', 'fz_N', 'mx_Nm', 'my_Nm', 'mz_Nm',
             'Fmag_N', 'Mmag_Nm')}
    with open(path, 'r', newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                vals = {k: float(row[k]) for k in cols}
            except (KeyError, ValueError):
                continue   # 壊れた行/空行は飛ばす
            for k in cols:
                cols[k].append(vals[k])
    return cols


def crop_time(d, tmin=None, tmax=None):
    """時刻 t_s が [tmin, tmax] の行だけを残して d を破壊的に切り詰める。

    tmin/tmax は None で「制限なし」。研磨開始直後の突入スパイクや、末尾の
    退避（後退）でできる「研磨でない山」をグラフと統計の両方から丸ごと除ける。
    残った行数を返す（0 なら呼び出し側で元に戻す等の判断に使う）。
    """
    t = d['t_s']
    keep = [i for i in range(len(t))
            if (tmin is None or t[i] >= tmin) and (tmax is None or t[i] <= tmax)]
    if len(keep) == len(t):
        return len(t)
    for k in d:
        col = d[k]
        d[k] = [col[i] for i in keep]
    return len(keep)


def cut_ranges(d, ranges):
    """時刻 t_s が ranges [(a, b), ...] のどれかに入る行を d から破壊的に削除する。

    砥石に当たっていない区間（姿勢反転・退避）をグラフと統計の両方から除くのに使う。
    削除した行数を返す。グラフでは削除した所が空白（線が途切れる）になる。
    """
    if not ranges:
        return 0
    t = d['t_s']
    keep = [i for i in range(len(t))
            if not any(a <= t[i] <= b for a, b in ranges)]
    removed = len(t) - len(keep)
    if removed:
        for k in d:
            col = d[k]
            d[k] = [col[i] for i in keep]
    return removed


def detect_noncontact_gaps(d, base, thr=1.5, tol=3.0, margin=0.3, min_gap=1.0):
    """研磨ログ d（差引前の生データ）と空運転 base から、砥石に当たっていない
    「姿勢反転の区間」と「末尾の退避区間」を探して [(a, b), ...] で返す。

    姿勢反転や退避では重力の向きが速く変わり、空運転と少しでも時刻がずれると
    差引後に山が残る。そこで各時刻の力ベクトル(fx,fy,fz)を、空運転の ±tol 秒以内の
    どれかと比べ、一番近いものとの差を「接触らしさ」とする（時刻ずれに強い）。
    差が thr[N] 以上の区間を接触とみなし、
      - 反転の時刻をまたぐ「前半最後の接触の終わり〜後半最初の接触の始まり」
      - 「最後の接触の終わり〜ログの末尾」
    を（margin 秒ずつ内側に縮めて）返す。min_gap 秒未満の区間は返さない。
    """
    t, ta = d['t_s'], base['t_s']
    if len(t) < 20 or len(ta) < 20:
        return []
    sg, sa, _ = detect_flip_split_air(d, base)
    off = (sa - sg) if (sg is not None and sa is not None) else 0.0
    gx, gy, gz = d['fx_N'], d['fy_N'], d['fz_N']
    bx, by, bz = base['fx_N'], base['fy_N'], base['fz_N']
    res = []
    n_out = 0
    for i in range(len(t)):
        c = t[i] + off
        a = bisect.bisect_left(ta, c - tol)
        b = bisect.bisect_right(ta, c + tol)
        if a >= b:
            # 空運転に対応する時刻が無い＝判定不能 → 削除しない（接触扱いで残す）。
            # 以前は非接触扱いにしていたため、空運転より長い研磨ログ（包丁・LS を
            # 変えたのに air を撮り直していない等）では後半が丸ごと消えていた。
            res.append(float('inf'))
            n_out += 1
            continue
        x, y, z = gx[i], gy[i], gz[i]
        res.append(min((x - bx[j]) ** 2 + (y - by[j]) ** 2 + (z - bz[j]) ** 2
                       for j in range(a, b)) ** 0.5)
    if n_out:
        lo_x = t[0] + off < ta[0] - tol
        hi_x = t[-1] + off > ta[-1] + tol
        where = '・'.join(w for w, f in (('先頭', lo_x), ('末尾', hi_x)) if f) or '一部'
        print('⚠ 研磨ログの%sが空運転(air.csv)の範囲外です（約 %.1f 秒ぶん）。'
              'この部分は自動削除せず表示します。'
              % (where, n_out * (t[-1] - t[0]) / max(1, len(t) - 1)))
        print('  研磨ログ %.1f 秒 / 空運転 %.1f 秒。包丁や LS を変えたら、'
              '包丁付き・今の LS で air.csv を撮り直してください（重力の差引もずれます）。'
              % (t[-1] - t[0], ta[-1] - ta[0]))
    segs = detect_segments(t, res, thr, min_dur=0.4, merge_gap=0.5)
    if not segs:
        return []
    out = []
    if sg is not None:
        before = [sb for sa_, sb in segs if t[sb] < sg]
        after = [sa_ for sa_, sb in segs if t[sa_] > sg]
        straddle = any(t[sa_] <= sg <= t[sb] for sa_, sb in segs)
        if before and after and not straddle:
            lo, hi = t[before[-1]] + margin, t[after[0]] - margin
            if hi - lo >= min_gap:
                out.append((lo, hi))
        # 片面がまるごと非接触のときは、その面を消さずに残して警告する。
        # （以前は「最後の接触〜末尾」の退避削除が反転をまたぎ、後半の面ごと消えていた）
        names = ('右 HaR', '左 HaL') if SIDE_ORDER == 'RL' else ('左 HaL', '右 HaR')
        for has, k in ((before or straddle, 0), (after or straddle, 1)):
            if not has:
                print('⚠ %s（反転の%s）は空運転との差が %.1f N 未満で、ほぼ砥石に当たっていません。'
                      'この面は自動削除せず表示します。' % (names[k], '前' if k == 0 else '後', thr))
        if not (after or straddle):
            return out     # 末尾の退避削除が反転をまたいで後半の面を消さないように
    lo, hi = t[segs[-1][1]] + margin, t[-1]
    if hi - lo >= min_gap:
        out.append((lo, hi))
    return out


def format_ranges(ranges):
    """[(110.0, 123.2), ...] → '110.0-123.2, 222.0-235.6'（パネル表示・端末用）。"""
    return ', '.join('%.1f-%.1f' % (a, b) for a, b in ranges)


def parse_ranges(text):
    """'110-123, 222-236' のような文字列を [(110.0, 123.0), ...] にする。
    区切りは , ; 空白、範囲は - ~ 〜 のどれでも可。読めない部分は ValueError。"""
    out = []
    for part in re.split(r'[,;、]+', text.strip()):
        part = part.strip()
        if not part:
            continue
        m = re.match(r'^\s*([-+]?\d+(?:\.\d*)?)\s*(?:-|~|〜|\s)\s*([-+]?\d+(?:\.\d*)?)\s*$',
                     part)
        if not m:
            raise ValueError('区間の書き方が読めません: %r（例: 110-123, 222-236）' % part)
        a, b = float(m.group(1)), float(m.group(2))
        out.append((min(a, b), max(a, b)))
    return out


def resolve_cuts(cut_spec, d_raw, base):
    """cut_spec='auto' なら空運転から自動検出、リストならそのまま返す。"""
    if cut_spec == 'auto':
        if base and base.get('t_s'):
            return detect_noncontact_gaps(d_raw, base)
        return []
    return list(cut_spec or [])


def _with_gaps(t, y):
    """時刻が大きく飛んでいる所（削除した区間）に NaN を挟み、線を途切れさせる。"""
    n = len(t)
    if n < 3:
        return t, y
    dts = sorted(t[i + 1] - t[i] for i in range(n - 1))
    jump = max(1.0, 10.0 * dts[len(dts) // 2])
    tx, yy = [t[0]], [y[0]]
    for i in range(1, n):
        if t[i] - t[i - 1] > jump:
            tx.append(0.5 * (t[i] + t[i - 1]))
            yy.append(float('nan'))
        tx.append(t[i]); yy.append(y[i])
    return tx, yy


# force_log CSV に必須の列（これが揃っていないものは「関係ないCSV」とみなす）
REQUIRED_COLS = ('t_s', 'fx_N', 'fy_N', 'fz_N', 'mx_Nm', 'my_Nm', 'mz_Nm',
                 'Fmag_N', 'Mmag_Nm')


def load_and_validate(path):
    """CSV を読み込み、force_log 形式かどうか検証して列dictを返す。

    force_log 形式でない/データが無い場合は分かりやすいメッセージの ValueError を送出する
    （ドラッグ&ドロップで誤って関係ないCSVを入れたときにエラー表示するため）。
    """
    if not os.path.isfile(path):
        raise ValueError('ファイルが見つかりません:\n' + path)
    if not path.lower().endswith('.csv'):
        raise ValueError('CSVファイルではありません:\n' + os.path.basename(path))
    try:
        with open(path, 'r', newline='', encoding='utf-8', errors='replace') as f:
            header = next(csv.reader(f), [])
    except Exception as e:
        raise ValueError('ファイルを開けません:\n%s' % e)
    missing = [c for c in REQUIRED_COLS if c not in header]
    if missing:
        raise ValueError('force_log 形式のCSVではありません。\n'
                         '必要な列が足りません: ' + ', '.join(missing))
    d = load_log(path)
    if not d['t_s']:
        raise ValueError('数値データの行がありません:\n' + os.path.basename(path))
    return d


def _interp(x, xs, ys):
    """xs（昇順）に対する ys を x で線形補間。範囲外は端値で外挿。"""
    n = len(xs)
    if n == 0:
        return 0.0
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    lo, hi = 0, n - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if xs[mid] <= x:
            lo = mid
        else:
            hi = mid
    span = xs[hi] - xs[lo]
    if span <= 0:
        return ys[lo]
    r = (x - xs[lo]) / span
    return ys[lo] + r * (ys[hi] - ys[lo])


def _pearson(a, b):
    """2系列の相関係数（-1..1）。分散0なら0。"""
    n = len(a)
    if n < 2:
        return 0.0
    ma = sum(a) / n
    mb = sum(b) / n
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va <= 0 or vb <= 0:
        return 0.0
    cov = sum((a[i] - ma) * (b[i] - mb) for i in range(n))
    return cov / (va ** 0.5 * vb ** 0.5)


def estimate_baseline_shift(d, base, max_lag=20.0, step=0.1):
    """研磨(d)と空運転(base)の |F| 波形が最もそろう時間シフト s を推定して返す。

    LSが同一なら動作は同尺で、記録開始ボタンのタイミングだけずれる。そのズレを、
    姿勢プラトー＋パスの山（歯）の共通パターンで相互相関（相関係数最大）して求める。
    返り値 s は apply_baseline(d, base, shift=s) にそのまま渡せる（base側を s 進めて d に合わせる）。
    戻り値: (s, corr)
    """
    td, yd = d['t_s'], d['Fmag_N']
    tb, yb = base['t_s'], base['Fmag_N']
    if len(td) < 2 or len(tb) < 2:
        return 0.0, 0.0
    n = int((td[-1] - td[0]) / step)
    grid = [td[0] + i * step for i in range(n + 1)]
    fd = [_interp(g, td, yd) for g in grid]
    best_s, best_c = 0.0, -2.0
    s = -max_lag
    while s <= max_lag + 1e-9:
        idx = [i for i, g in enumerate(grid) if tb[0] <= g + s <= tb[-1]]
        if len(idx) > 50:
            a = [fd[i] for i in idx]
            b = [_interp(grid[i] + s, tb, yb) for i in idx]
            c = _pearson(a, b)
            if c > best_c:
                best_c, best_s = c, s
        s += step
    return best_s, best_c


def apply_baseline(d, base, shift=0.0):
    """空運転(base)の各成分を時刻で補間して d から差し引き、重力/姿勢オフセットを除去する。

    両方とも「プログラム開始」を起点に記録している前提（同じkenmaなので時間軸が揃う）。
    ズレがあれば shift[s] で base 側の時刻をずらして合わせる。
    差し引き後に Fmag/Mmag を再計算する。
    """
    bt = base['t_s']
    comps = ('fx_N', 'fy_N', 'fz_N', 'mx_Nm', 'my_Nm', 'mz_Nm')
    for i, t in enumerate(d['t_s']):
        for k in comps:
            d[k][i] -= _interp(t + shift, bt, base[k])
        fx, fy, fz = d['fx_N'][i], d['fy_N'][i], d['fz_N'][i]
        mx, my, mz = d['mx_Nm'][i], d['my_Nm'][i], d['mz_Nm'][i]
        d['Fmag_N'][i] = (fx * fx + fy * fy + fz * fz) ** 0.5
        d['Mmag_Nm'][i] = (mx * mx + my * my + mz * mz) ** 0.5
    return d


def apply_baseline_persides(d, base, order=None, base_order=None):
    """研磨(d)と空運転(base)を「右姿勢/左姿勢のブロック」に分け、サイドごとに整列して差し引く。

    重力は姿勢だけで決まり、空運転には右姿勢・左姿勢の両ブロックが入っている。各ブロックを
    研磨の順番 order / base_order（'RL'=前半が右HaR、'LR'=前半が左HaL。省略時 SIDE_ORDER）で
    対応づけ、ブロック内の歯パターンで個別整列して引く。研磨と空運転で順番が違っても、
    それぞれの順番を渡せば同じ空運転1本で差し引ける。
    順番が同じなら J6反転の時刻どうしを合わせ、±2s だけ歯の形で微調整する。相関が
    PERSIDE_MIN_CORR 未満（空運転の片側が平坦で歯が無い等）なら微調整しない。
    境界検出に失敗したら全体整列にフォールバック。
    戻り値: 診断文字列リスト。
    """
    order = order or SIDE_ORDER
    base_order = base_order or order
    comps = ('fx_N', 'fy_N', 'fz_N', 'mx_Nm', 'my_Nm', 'mz_Nm', 'Fmag_N', 'Mmag_Nm')
    tg, ta = d['t_s'], base['t_s']
    # 研磨側の反転は空運転の重力段差を手本に探す（研磨の接触段差との取り違え防止）
    sg, sa, notes = detect_flip_split_air(d, base)
    if sg is None or sa is None:
        s, c = estimate_baseline_shift(d, base)
        apply_baseline(d, base, shift=s)
        return notes + ['サイド別整列に失敗→全体整列で差引 (shift=%.2fs, corr=%.3f)' % (s, c)]

    def idx_at(t, val):
        for i in range(len(t)):
            if t[i] >= val:
                return i
        return len(t)

    gi, ai = idx_at(tg, sg), idx_at(ta, sa)
    gblocks = {'1': (0, gi), '2': (gi, len(tg))}
    ablocks = {'1': (0, ai), '2': (ai, len(ta))}

    # 研磨の順番（時間順）で右/左を割り当てる。重力レベルの高低は零点姿勢で入れ替わるので使わない
    def label(blocks, order_):
        return {order_[0]: blocks['1'], order_[1]: blocks['2']}

    gl, al = label(gblocks, order), label(ablocks, base_order)
    same = (order == base_order)
    out = notes + ['サイド別に整列して差引（研磨順 %s / 空運転順 %s, 反転 研磨%.1fs / 空運転%.1fs）:'
                   % (order, base_order, sg, sa)]
    for side, jp in (('R', '右 HaR'), ('L', '左 HaL')):
        ga, gb = gl[side]
        aa, ab = al[side]
        if same:
            # 同じ順番なら「J6反転の時刻」どうしを合わせる（物理的な共通イベントで確実）。
            # そこから ±2s だけ歯の形で微調整する。
            g0, a0, lag = 0.0, sa - sg, 2.0
        else:
            # 順番が違うときはブロック先頭どうしを合わせて広く探す
            g0, a0, lag = tg[ga], ta[aa], 20.0
        gsub = {k: (d[k][ga:gb] if k != 't_s' else [x - g0 for x in tg[ga:gb]])
                for k in d}
        asub = {k: (base[k][aa:ab] if k != 't_s' else [x - a0 for x in ta[aa:ab]])
                for k in base}
        sh, c = estimate_baseline_shift(gsub, asub, max_lag=lag)
        if c >= PERSIDE_MIN_CORR:
            note = 'corr %.3f' % c
        else:
            # 空運転の片側が平坦（零点姿勢と同じ側）などで歯の形が無い → 微調整せず基準合わせのまま
            sh = 0.0
            note = 'corr %.3f が低い→微調整なし' % c
        apply_baseline(gsub, asub, shift=sh)
        for k in comps:
            d[k][ga:gb] = gsub[k]
        out.append('  %s: 空運転を %+.2fs ずらして差引 (%s)' % (jp, (a0 - g0) + sh, note))
    return out


def _argmax(values):
    """最大値のインデックスと値を返す。空なら (None, None)。"""
    if not values:
        return None, None
    idx = max(range(len(values)), key=lambda i: values[i])
    return idx, values[idx]


def summarize(d):
    """統計を dict で返す（表示・タイトル用）。"""
    t = d['t_s']
    s = {}
    s['n'] = len(t)
    s['dur'] = (t[-1] - t[0]) if len(t) >= 2 else 0.0
    s['rate'] = (s['n'] / s['dur']) if s['dur'] > 0 else 0.0
    fi, fmax = _argmax(d['Fmag_N'])
    mi, mmax = _argmax(d['Mmag_Nm'])
    s['fmax'] = fmax
    s['fmax_t'] = t[fi] if fi is not None else None
    s['mmax'] = mmax
    s['mmax_t'] = t[mi] if mi is not None else None
    s['fmean'] = (sum(d['Fmag_N']) / len(d['Fmag_N'])) if d['Fmag_N'] else 0.0
    return s


def _add_top_headroom(ax, frac=0.28):
    """凡例(upper right)がデータの曲線に重ならないよう、上側にだけ余白を足す。"""
    y0, y1 = ax.get_ylim()
    ax.set_ylim(y0, y1 + frac * (y1 - y0))


def make_figure(d, s, title, contact=None, style=None, fig=None, split=None):
    import matplotlib.pyplot as plt
    S = style or STYLE

    t = d['t_s']
    if fig is None:
        fig, (ax1, ax2) = plt.subplots(2, 1, sharex=True,
                                       figsize=(S['figsize_w'], S['figsize_h']))
    else:
        # 既存の図に描き直す（CSVをドロップで差し替えたときに使う）
        fig.clear()
        ax1, ax2 = fig.subplots(2, 1, sharex=True)

    lwc, lwm = S['lw_component'], S['lw_mag']
    leg = dict(loc=S['legend_loc'], ncol=4, framealpha=0.9)
    if S['legend_fontsize']:
        leg['fontsize'] = S['legend_fontsize']

    lines = {}   # 'fx','fy',... -> Line2D（操作パネルから触れるよう常に生成し可視だけ切替）

    # --- 上段: 力 [N] ---
    fseries = (('fx', 'fx_N', 'color_x', 'label_fx', lwc),
               ('fy', 'fy_N', 'color_y', 'label_fy', lwc),
               ('fz', 'fz_N', 'color_z', 'label_fz', lwc),
               ('fmag', 'Fmag_N', 'color_mag', 'label_fmag', lwm))
    for key, col, ckey, lkey, lw in fseries:
        (ln,) = ax1.plot(*_with_gaps(t, d[col]), color=S[ckey], lw=lw,
                         ls=S.get('ls_' + key, '-'), label=S[lkey])
        ln.set_visible(S['show_' + key])
        lines[key] = ln
    # 最大点の注釈・マーカー（後からON/OFFできるよう常に生成し可視だけ制御）
    ax1._maxann = ax1._maxdot = None
    if s['fmax_t'] is not None:
        ax1._maxann = ax1.annotate('max |F| = %.1f N' % s['fmax'],
                                   xy=(s['fmax_t'], s['fmax']),
                                   xytext=(8, -14), textcoords='offset points',
                                   fontsize=S['annotate_fontsize'], color=S['color_mag'])
        (ax1._maxdot,) = ax1.plot([s['fmax_t']], [s['fmax']], 'o',
                                  color=S['color_mag'], ms=5)
        vis = S['annotate_max'] and S['show_fmag']
        ax1._maxann.set_visible(vis)
        ax1._maxdot.set_visible(vis)
    ax1.set_ylabel(S['force_ylabel'])
    ax1.set_title(title, fontsize=S['title_fontsize'])
    if S['force_ylim_min'] is not None or S['force_ylim_max'] is not None:
        ax1.set_ylim(S['force_ylim_min'], S['force_ylim_max'])
    else:
        _add_top_headroom(ax1)

    # --- 下段: モーメント [N*m] ---
    mseries = (('mx', 'mx_Nm', 'color_x', 'label_mx', lwc),
               ('my', 'my_Nm', 'color_y', 'label_my', lwc),
               ('mz', 'mz_Nm', 'color_z', 'label_mz', lwc),
               ('mmag', 'Mmag_Nm', 'color_mag', 'label_mmag', lwm))
    for key, col, ckey, lkey, lw in mseries:
        (ln,) = ax2.plot(*_with_gaps(t, d[col]), color=S[ckey], lw=lw,
                         ls=S.get('ls_' + key, '-'), label=S[lkey])
        ln.set_visible(S['show_' + key])
        lines[key] = ln
    ax2.set_ylabel(S['moment_ylabel'])
    ax2.set_xlabel(S['xlabel'])
    if S['moment_ylim_min'] is not None or S['moment_ylim_max'] is not None:
        ax2.set_ylim(S['moment_ylim_min'], S['moment_ylim_max'])
    else:
        _add_top_headroom(ax2)

    # 力(上段)にも Time[s] 軸を出す（sharexで隠れる下端目盛りを復活）
    if S['force_xaxis']:
        ax1.tick_params(labelbottom=True)
        ax1.set_xlabel(S['xlabel'])

    _refresh_legend(ax1, lines, ('fx', 'fy', 'fz', 'fmag'), leg)
    _refresh_legend(ax2, lines, ('mx', 'my', 'mz', 'mmag'), leg)

    # --- 左右(HaR/HaL)サマリ文字列を用意（--sides のとき。表示は操作パネル下部）---
    #   端末と同じ数値を画面でも見えるように。ASCIIのみ（matplotlibで豆腐回避）。
    #   パネルにのみ描くので保存PNGには入らない。
    fig._side_summary_text = (
        sides_overlay_text(d, split) if S.get('show_side_summary') else None)

    # --- 表示する時間範囲（xlim）---
    if S['xlim_min'] is not None or S['xlim_max'] is not None:
        ax1.set_xlim(S['xlim_min'], S['xlim_max'])

    # --- 加工区間（|F|>=contact）を薄く塗る（任意）---
    for ax in (ax1, ax2):
        ax._shade_patches = []
        if contact is not None:
            ax._shade_patches = _shade_contact(
                ax, t, d['Fmag_N'], contact,
                color=S['contact_color'], alpha=S['contact_alpha'])
            for p in ax._shade_patches:
                p.set_visible(S['show_shade'])

    # --- 各要素の表示ON/OFF（グリッド/タイトル/凡例/軸）---
    for ax in (ax1, ax2):
        if S['show_grid']:
            ax.grid(True, color=S['grid_color'], lw=S['grid_lw'])
        else:
            ax.grid(False)
        ax.get_yaxis().set_visible(S['show_yaxis'])
    ax1.title.set_visible(S['show_title'])
    # 横軸: 下段は show_xaxis、上段は show_xaxis かつ force_xaxis
    ax2.get_xaxis().set_visible(S['show_xaxis'])
    ax1.get_xaxis().set_visible(S['show_xaxis'] and S['force_xaxis'])
    if not S['show_legend']:
        for ax in (ax1, ax2):
            if ax.get_legend():
                ax.get_legend().set_visible(False)

    fig.tight_layout()
    # パネルから触れるようハンドルを図に保持
    fig._fml = {'ax1': ax1, 'ax2': ax2, 'lines': lines, 'leg': leg,
                'style': S, 'title_text': title}
    return fig, ax1, ax2, lines, leg


def save_axes_region(fig, axes_list, out_path, dpi):
    """図の中の指定axes（と付随ラベル/凡例）だけを切り出してPNG保存する。
    現在の見た目（色・表示ON/OFF・範囲など操作パネルでの変更）を反映する。
    保存画像にはタイトル（キャプション）は入れない（画面表示上は残す）。"""
    from matplotlib.transforms import Bbox
    # タイトルを一時的に隠して保存（tightbbox もタイトル分を確保しなくなる）
    hidden = [ax.title for ax in fig.axes
              if ax.title.get_text() and ax.title.get_visible()]
    for t in hidden:
        t.set_visible(False)
    try:
        fig.canvas.draw()
        r = fig.canvas.get_renderer()
        bb = Bbox.union([ax.get_tightbbox(r) for ax in axes_list])
        ext = bb.transformed(fig.dpi_scale_trans.inverted())
        ext = ext.padded(0.12)   # 各辺に約0.12インチだけ余白（隣のグラフを巻き込まない）
        fig.savefig(out_path, bbox_inches=ext, dpi=dpi)
    finally:
        for t in hidden:
            t.set_visible(True)
        fig.canvas.draw_idle()
    return out_path


def _refresh_legend(ax, lines, keys, leg_kwargs):
    """可視な線だけで凡例を作り直す（系列ON/OFFに追従させるため）。"""
    handles = [lines[k] for k in keys if lines[k].get_visible()]
    if handles:
        ax.legend(handles, [h.get_label() for h in handles], **leg_kwargs)
    elif ax.get_legend():
        ax.get_legend().remove()


# X/Y/Z/合成 の色を系列に割り当てる配色テーマ（操作パネルの色ボタン用）
COLOR_THEMES = {
    'Default': ('#D55E00', '#009E73', '#0072B2', '#222222'),
    'Vivid':   ('#E6194B', '#3CB44B', '#4363D8', '#000000'),
    'Warm':    ('#D7263D', '#F46036', '#2E294E', '#1B1B1E'),
    'Mono':    ('#333333', '#777777', '#AAAAAA', '#000000'),
}


def add_control_panel(fig, ax1, ax2, lines, leg, save_base=None, save_dpi=120):
    """グラフ右側に操作パネルを常時表示する（カード状にグループ分け）。

    Series/Elements の表示ON/OFF・表示範囲・配色・線種（成分別）・軸ラベルの編集・
    力/モーメントの個別保存（保存結果を画面にも表示）・タイトル変更。保存は「力だけ」
    「モーメントだけ」のクリーンな単体PNG（操作パネル・隣のグラフ・タイトルは入らない）。
    """
    from matplotlib.widgets import CheckButtons, TextBox, Button
    from matplotlib.patches import FancyBboxPatch

    S = fig._fml['style'] if hasattr(fig, '_fml') else STYLE
    fig.set_size_inches(max(fig.get_figwidth(), 16.0), max(fig.get_figheight(), 10.5))
    fig.subplots_adjust(left=0.055, right=0.60, top=0.95, bottom=0.075, hspace=0.22)

    # 版を図の右上隅に小さく（パネルは保存PNGより後に付くので保存画像には入らない）
    fig.text(0.988, 0.989, 'ver ' + APP_VERSION, ha='right', va='center',
             fontsize=7.5, color='#9aa0a6')
    if getattr(fig, '_dnd_filter', None) is not None:
        fig.text(0.62, 0.989, 'Drop force_log / air CSV onto this window (both at once OK)',
                 ha='left', va='center', fontsize=7.5, color='#9aa0a6')

    keep = []
    fkeys = ('fx', 'fy', 'fz', 'fmag')
    mkeys = ('mx', 'my', 'mz', 'mmag')

    # ---- 配置・配色をパネル全体で一貫させる共通定義 ----
    L, R = 0.655, 0.988
    W = R - L
    HEAD_C, SUB_C = '#2b2b2b', '#5f6368'
    BTN_C, BTN_HOVER = '#eceef1', '#dbe0e7'

    def card(y0, y1):
        """[y0, y1] を覆う角丸の薄いカード背景（グループの視認性を上げる）。
        カード同士は CARD_GAP だけ離す（はみ出し用の余白を付けると隣と重なる）。"""
        pad = 0.008
        fig.patches.append(FancyBboxPatch(
            (L - pad, y0), W + 2 * pad, y1 - y0,
            boxstyle='round,pad=0,rounding_size=0.012', transform=fig.transFigure,
            zorder=-10, facecolor='#f6f7f9', edgecolor='#d6d9df', linewidth=1.0))

    def head(x, y, s, size=10.5):
        fig.text(x, y, s, fontsize=size, color=HEAD_C, fontweight='bold',
                 ha='left', va='center')

    def note(x, y, s, size=8, ha='left'):
        fig.text(x, y, s, fontsize=size, color=SUB_C, ha=ha, va='center')

    def button_row(y, h, items, make_cb, hover=BTN_HOVER, keepmap=None):
        """L..R に等間隔で並べるボタン行。keepmap を渡すと {val: Button} を書き込む。"""
        n = len(items); gap = 0.009; w = (W - (n - 1) * gap) / n
        for i, (label, val) in enumerate(items):
            b = Button(fig.add_axes([L + i * (w + gap), y, w, h]), label,
                       color=BTN_C, hovercolor=hover)
            b.label.set_fontsize(9.5)
            b.on_clicked(make_cb(val)); keep.append(b)
            if keepmap is not None:
                keepmap[val] = b

    def redraw_legends():
        _refresh_legend(ax1, lines, fkeys, leg)
        _refresh_legend(ax2, lines, mkeys, leg)

    # =====================================================================
    #  1) Series / Elements（表示ON/OFF）
    # =====================================================================
    card(0.726, 0.978)
    head(L + 0.006, 0.962, 'Series')
    head(0.826, 0.962, 'Elements')

    order = [('fx', 'Fx'), ('fy', 'Fy'), ('fz', 'Fz'), ('fmag', '|F|'),
             ('mx', 'Mx'), ('my', 'My'), ('mz', 'Mz'), ('mmag', '|M|')]
    slabels = [lb for _, lb in order]
    ax_s = fig.add_axes([0.664, 0.732, 0.150, 0.220]); ax_s.set_axis_off()
    scolors = [lines[k].get_color() for k, _ in order]
    try:
        chk_s = CheckButtons(ax_s, slabels, [lines[k].get_visible() for k, _ in order],
                             frame_props={'s': 92, 'facecolor': 'white',
                                          'edgecolor': '#9aa0a6', 'linewidth': 1.1},
                             check_props={'s': 92, 'facecolor': scolors},
                             label_props={'color': scolors})
    except TypeError:
        chk_s = CheckButtons(ax_s, slabels, [lines[k].get_visible() for k, _ in order])

    def on_series(label):
        k = order[slabels.index(label)][0]
        lines[k].set_visible(not lines[k].get_visible())
        redraw_legends(); fig.canvas.draw_idle()
    chk_s.on_clicked(on_series); keep.append(chk_s)

    grid_on = [S['show_grid']]
    has_max = getattr(ax1, '_maxann', None) is not None
    pstate = getattr(fig, '_plotstate', {})
    has_air = bool(pstate.get('air'))     # 空運転CSVがある時だけ Baseline トグルを出す
    elabels = ['Title', 'Legend', 'X-axis', 'Y-axis', 'Grid', 'Shade', 'Max pt']
    estate = [ax1.title.get_visible(),
              bool(ax1.get_legend() and ax1.get_legend().get_visible()),
              ax2.get_xaxis().get_visible(), ax1.get_yaxis().get_visible(),
              grid_on[0], any(p.get_visible() for p in ax1._shade_patches),
              bool(has_max and ax1._maxann.get_visible())]
    if has_air:
        elabels.append('Baseline')
        estate.append(bool(pstate.get('baseline_on')))
    ax_e = fig.add_axes([0.827, 0.732, 0.150, 0.220]); ax_e.set_axis_off()
    try:
        chk_e = CheckButtons(ax_e, elabels, estate,
                             frame_props={'s': 92, 'facecolor': 'white',
                                          'edgecolor': '#9aa0a6', 'linewidth': 1.1},
                             check_props={'s': 92, 'facecolor': '#444444'})
    except TypeError:
        chk_e = CheckButtons(ax_e, elabels, estate)

    def on_element(label):
        if label == 'Title':
            ax1.title.set_visible(not ax1.title.get_visible())
        elif label == 'Legend':
            for ax in (ax1, ax2):
                lg = ax.get_legend()
                if lg:
                    lg.set_visible(not lg.get_visible())
        elif label == 'X-axis':
            v = not ax2.get_xaxis().get_visible()
            ax2.get_xaxis().set_visible(v)
            ax1.get_xaxis().set_visible(v and S['force_xaxis'])
        elif label == 'Y-axis':
            v = not ax1.get_yaxis().get_visible()
            for ax in (ax1, ax2):
                ax.get_yaxis().set_visible(v)
        elif label == 'Grid':
            grid_on[0] = not grid_on[0]
            for ax in (ax1, ax2):
                if grid_on[0]:
                    ax.grid(True, color=S['grid_color'], lw=S['grid_lw'])
                else:
                    ax.grid(False)
        elif label == 'Shade':
            for ax in (ax1, ax2):
                for pch in ax._shade_patches:
                    pch.set_visible(not pch.get_visible())
        elif label == 'Max pt':
            if getattr(ax1, '_maxann', None) is not None:
                v = not ax1._maxann.get_visible()
                ax1._maxann.set_visible(v)
                ax1._maxdot.set_visible(v)
        elif label == 'Baseline':
            # 空運転差引の ON/OFF。図とパネルを作り直す重い処理なので、今のクリック
            # コールバックが終わってから実行（このパネル自身を作り直すため）。
            _defer_baseline_toggle()
            return
        fig.canvas.draw_idle()
    chk_e.on_clicked(on_element); keep.append(chk_e)

    def _defer_baseline_toggle():
        st = getattr(fig, '_plotstate', None)
        if not st:
            return

        def _do():
            render_csv(fig, st['csv'], st['style'], st['contact'],
                       baseline_on=not st['baseline_on'], with_panel=st['with_panel'],
                       air=st.get('air'), cuts=st.get('cut_spec', 'auto'))
        try:
            timer = fig.canvas.new_timer(interval=10)

            def _cb():
                timer.stop()
                try:
                    _do()
                except Exception as e:
                    print('Baseline切替エラー:', e)
            timer.add_callback(_cb)
            fig._baseline_timer = timer   # GC防止
            timer.start()
        except Exception:
            _do()   # タイマ非対応バックエンドでは即実行

    # =====================================================================
    #  2) View range（X = データのカット / F・M = 軸範囲）
    # =====================================================================
    card(0.574, 0.714)
    head(L + 0.006, 0.698, 'View range')
    b_auto = Button(fig.add_axes([0.872, 0.688, 0.108, 0.021]), 'Auto all',
                    color=BTN_C, hovercolor=BTN_HOVER)
    b_auto.label.set_fontsize(9.0)

    def on_auto(_):
        for ax in (ax1, ax2):
            ax.relim(); ax.autoscale()
        fig.canvas.draw_idle()
    b_auto.on_clicked(on_auto); keep.append(b_auto)

    note(L + 0.006, 0.677, 'X = cut data (axis fixed) · F/M = axis range · wheel = +/-step (Shift x0.1)')
    note(0.757, 0.661, 'min', ha='center'); note(0.857, 0.661, 'max', ha='center')

    def _autoscale_axis(ax_target, axis):
        ax_target.relim()
        ax_target.autoscale(enable=True, axis=axis)
        fig.canvas.draw_idle()

    range_rows = []   # (tb_min, tb_max, ax_target, axis, step, fmt)

    def _get_lim(ax_target, axis):
        return ax_target.get_xlim() if axis == 'x' else ax_target.get_ylim()

    def _set_lim(ax_target, axis, lo, hi):
        (ax_target.set_xlim if axis == 'x' else ax_target.set_ylim)(lo, hi)
        fig.canvas.draw_idle()

    def _show_lim(row):
        """今の表示範囲を min/max 欄に書く（入力中の欄は触らない・submit は発火させない）。"""
        tb_lo, tb_hi, ax_target, axis, _step, fmt = row
        lo, hi = _get_lim(ax_target, axis)
        for tb, v in ((tb_lo, lo), (tb_hi, hi)):
            if not tb.capturekeystrokes:
                tb.text_disp.set_text(fmt % v)

    def make_range_box(y, label, ax_target, axis, step, fmt):
        # min 欄・max 欄＋その軸だけのオートスケール "auto" ボタンを1行に置く。
        # 欄には現在の表示範囲が出ていて、マウスを乗せてホイールで step ずつ増減できる。
        tb_lo = TextBox(fig.add_axes([0.712, y, 0.090, 0.022]), label, initial='')
        tb_hi = TextBox(fig.add_axes([0.812, y, 0.090, 0.022]), '', initial='')
        row = (tb_lo, tb_hi, ax_target, axis, step, fmt)

        def submit(which):
            def f(text):
                text = text.strip()
                try:
                    if text == '':
                        _autoscale_axis(ax_target, axis)
                        return
                    lo, hi = _get_lim(ax_target, axis)
                    v = float(text.replace(',', ''))
                    if which == 0:
                        lo = v
                    else:
                        hi = v
                    if lo < hi:
                        _set_lim(ax_target, axis, lo, hi)
                except Exception:
                    pass
                _show_lim(row)
            return f
        tb_lo.on_submit(submit(0)); tb_hi.on_submit(submit(1))
        keep.extend([tb_lo, tb_hi])
        b = Button(fig.add_axes([0.910, y, 0.070, 0.022]), 'auto',
                   color=BTN_C, hovercolor=BTN_HOVER)
        b.label.set_fontsize(8.5)
        b.on_clicked(lambda _e: _autoscale_axis(ax_target, axis)); keep.append(b)
        ax_target.callbacks.connect('xlim_changed' if axis == 'x' else 'ylim_changed',
                                    lambda _ax: _show_lim(row))
        range_rows.append(row)
        _show_lim(row)
    make_range_box(0.608, 'F [N]', ax1, 'y', 1.0, '%.1f')
    make_range_box(0.582, 'M [Nm]', ax2, 'y', 0.1, '%.2f')

    def on_range_scroll(ev):
        # min/max 欄の上でホイール：上で +step、下で -step（Shift で 1/10 刻み）。
        # 刻みの倍数にそろえる（-13.36 -> -13 -> -12 ...）。min>=max になる操作は無視。
        if ev.inaxes in (tb_trim_min.ax, tb_trim_max.ax):
            trim_scroll(ev)
            return
        for row in range_rows:
            tb_lo, tb_hi, ax_target, axis, step, _fmt = row
            if ev.inaxes not in (tb_lo.ax, tb_hi.ax):
                continue
            if 'shift' in (ev.key or '').lower():
                step = step / 10.0
            n = ev.step if ev.step else (1 if ev.button == 'up' else -1)
            lo, hi = _get_lim(ax_target, axis)
            i = 0 if ev.inaxes is tb_lo.ax else 1
            v = (lo, hi)[i]
            k = v / step
            k = (math.floor(k + 1e-9) + n) if n > 0 else (math.ceil(k - 1e-9) + n)
            v = round(k * step, 6)
            lo, hi = (v, hi) if i == 0 else (lo, v)
            if lo < hi:
                _set_lim(ax_target, axis, lo, hi)
            return

    class _Conn:   # render_csv の disconnect_events() で外せるように包む
        def __init__(self, cid):
            self.cid = cid
        def disconnect_events(self):
            fig.canvas.mpl_disconnect(self.cid)
    keep.append(_Conn(fig.canvas.mpl_connect('scroll_event', on_range_scroll)))

    # --- X row = cut data: points outside [min, max] are removed from the
    #   lines, while the axis range stays fixed (only the waveform disappears).
    #   Wheel over a box steps it by 1 s (Shift = 0.1 s); number + Enter also
    #   works; 'auto' restores all data. The title / terminal L/R summary use the
    #   startup values; to update those numbers too, rerun e.g.
    #   plot_sides.bat --trim 0 254
    _orig_xy = {}   # key -> (xdata, ydata): stash originals once

    def _num(s):
        s = s.strip()
        if s in ('', '-', 'auto'):
            return None
        try:
            return float(s.replace(',', ''))
        except ValueError:
            return None

    def apply_trim(_=None):
        lo = _num(tb_trim_min.text)
        hi = _num(tb_trim_max.text)
        for key, ln in lines.items():
            if key not in _orig_xy:
                _orig_xy[key] = (list(ln.get_xdata()), list(ln.get_ydata()))
            ox, oy = _orig_xy[key]
            if lo is None and hi is None:
                ln.set_data(ox, oy)                      # both empty -> restore
                continue
            keep_xy = [(x, y) for x, y in zip(ox, oy)
                       if (lo is None or x >= lo) and (hi is None or x <= hi)]
            ln.set_data([p[0] for p in keep_xy], [p[1] for p in keep_xy])
        # 軸の範囲は動かさない（波形だけ消す）。範囲を合わせ直すなら Auto all / auto
        for ax in (ax1, ax2):
            ax.set_xlim(ax.get_xlim()); ax.set_ylim(ax.get_ylim())
        fig.canvas.draw_idle()

    def _data_trange():
        ts = [x for key, ln in lines.items()
              for x in (_orig_xy[key][0] if key in _orig_xy else ln.get_xdata())]
        return (min(ts), max(ts)) if ts else (0.0, 0.0)

    def trim_scroll(ev):
        # X(カット)欄の上でホイール：1 s ずつ（Shift で 0.1 s）。空欄ならデータの端から始める
        step = 0.1 if 'shift' in (ev.key or '').lower() else 1.0
        n = ev.step if ev.step else (1 if ev.button == 'up' else -1)
        t0, t1 = _data_trange()
        lo, hi = _num(tb_trim_min.text), _num(tb_trim_max.text)
        is_min = ev.inaxes is tb_trim_min.ax
        v = (lo if lo is not None else t0) if is_min else (hi if hi is not None else t1)
        k = v / step
        k = (math.floor(k + 1e-9) + n) if n > 0 else (math.ceil(k - 1e-9) + n)
        v = round(k * step, 6)
        new_lo, new_hi = (v, hi) if is_min else (lo, v)
        if (new_lo if new_lo is not None else t0) >= (new_hi if new_hi is not None else t1):
            return
        (tb_trim_min if is_min else tb_trim_max).set_val('%.1f' % v)   # -> apply_trim

    # X 行 = データのカット（軸は固定）。欄には今の表示データの始め/終わりの時刻が出る。
    #   ホイールで 1 s ずつ（Shift で 0.1 s）、または数値 + Enter。auto で全データに戻す。
    def _full_texts():
        t0, t1 = _data_trange()
        return '%.1f' % (math.floor(t0 * 10) / 10.0), '%.1f' % (math.ceil(t1 * 10) / 10.0)
    y_cut = 0.634
    tb_trim_min = TextBox(fig.add_axes([0.712, y_cut, 0.090, 0.022]), 'X [s]',
                          initial=_full_texts()[0])
    tb_trim_max = TextBox(fig.add_axes([0.812, y_cut, 0.090, 0.022]), '',
                          initial=_full_texts()[1])
    for _tb in (tb_trim_min, tb_trim_max):
        _tb.on_submit(apply_trim); keep.append(_tb)

    def reset_cut(_e=None):
        lo, hi = _full_texts()
        tb_trim_min.set_val(lo); tb_trim_max.set_val(hi)
    b_cut = Button(fig.add_axes([0.910, y_cut, 0.070, 0.022]), 'auto',
                   color=BTN_C, hovercolor=BTN_HOVER)
    b_cut.label.set_fontsize(8.5)
    b_cut.on_clicked(reset_cut); keep.append(b_cut)

    # =====================================================================
    #  3) Colors（配色テーマ）
    # =====================================================================
    card(0.488, 0.562)
    head(L + 0.006, 0.546, 'Colors')
    note(R - 0.006, 0.546, 'Mono also sets line styles', ha='right')

    def theme_cb(nm):
        def f(_e):
            cx, cy, cz, cm = COLOR_THEMES[nm]
            for k, c in (('fx', cx), ('fy', cy), ('fz', cz), ('fmag', cm),
                         ('mx', cx), ('my', cy), ('mz', cz), ('mmag', cm)):
                lines[k].set_color(c)
            # Mono は色で区別できないので、成分ごとに線種を自動で分けて区別可能にする。
            if nm == 'Mono':
                for k, ls in (('fx', '-'), ('fy', '--'), ('fz', ':'),
                              ('mx', '-'), ('my', '--'), ('mz', ':')):
                    lines[k].set_linestyle(ls)
            redraw_legends(); fig.canvas.draw_idle()
        return f
    button_row(0.498, 0.032, [(n, n) for n in COLOR_THEMES], theme_cb)

    # =====================================================================
    #  4) Line style（対象を選んでから線種＝成分ごとに変えられる）
    # =====================================================================
    card(0.358, 0.476)
    head(L + 0.006, 0.460, 'Line style')
    note(R - 0.006, 0.460, 'pick target, then style', ha='right')

    ls_groups = {
        'All': ('fx', 'fy', 'fz', 'fmag', 'mx', 'my', 'mz', 'mmag'),
        'X':   ('fx', 'mx'),
        'Y':   ('fy', 'my'),
        'Z':   ('fz', 'mz'),
        '|·|': ('fmag', 'mmag'),
    }
    ls_target = ['All']
    ls_tbtns = {}

    def hl_target():
        """現在選択中の対象ボタンだけをハイライトする。"""
        for nm, b in ls_tbtns.items():
            c = '#ffce7a' if nm == ls_target[0] else BTN_C
            b.color = c
            b.ax.set_facecolor(c)
        fig.canvas.draw_idle()

    def target_cb(nm):
        def f(_e):
            ls_target[0] = nm
            hl_target()
        return f
    button_row(0.410, 0.032,
               [('All', 'All'), ('X', 'X'), ('Y', 'Y'), ('Z', 'Z'),
                ('|·|', '|·|')],
               target_cb, hover='#ffe6b3', keepmap=ls_tbtns)

    def ls_cb(ch):
        def f(_e):
            for k in ls_groups[ls_target[0]]:
                lines[k].set_linestyle(ch)
            redraw_legends(); fig.canvas.draw_idle()
        return f
    button_row(0.368, 0.032, [('Solid', '-'), ('Dashed', '--'),
                              ('Dotted', ':'), ('DashDot', '-.')], ls_cb, hover='#c8e0ff')
    hl_target()

    # =====================================================================
    #  5) Axis labels（縦軸・横軸の表記を自由に変更）
    # =====================================================================
    card(0.240, 0.346)
    head(L + 0.006, 0.330, 'Axis labels')
    note(R - 0.006, 0.330, 'Enter to apply', ha='right')

    def make_label_box(y, label, setter, initial):
        tb = TextBox(fig.add_axes([0.775, y, R - 0.006 - 0.775, 0.022]), label, initial=initial)

        def submit(text):
            setter(text); fig.canvas.draw_idle()
        tb.on_submit(submit); keep.append(tb)
    make_label_box(0.300, 'X (time)', lambda tx: [ax1.set_xlabel(tx), ax2.set_xlabel(tx)],
                   ax2.get_xlabel())
    make_label_box(0.275, 'Y force', lambda tx: ax1.set_ylabel(tx), ax1.get_ylabel())
    make_label_box(0.250, 'Y moment', lambda tx: ax2.set_ylabel(tx), ax2.get_ylabel())

    # =====================================================================
    #  6) Save image（力だけ / モーメントだけ のクリーンな単体PNG）
    # =====================================================================
    card(0.160, 0.228)
    head(L + 0.006, 0.213, 'Save image')
    save_status = fig.text(R - 0.006, 0.213, 'current view -> PNG',
                           fontsize=8, color=SUB_C, ha='right', va='center')

    def save_cb(which):
        def f(_e):
            if not save_base:
                save_status.set_text('no save path (open a CSV first)')
                save_status.set_color('#b00020'); fig.canvas.draw_idle(); return
            # 'b' = 力＋モーメント両方（今の画面と同じ状態で <CSV名>.png に保存）
            axes = {'f': [ax1], 'm': [ax2], 'b': [ax1, ax2]}[which]
            suffix = {'f': '_force', 'm': '_moment', 'b': ''}[which]
            try:
                out = save_axes_region(fig, axes, save_base + suffix + '.png', save_dpi)
                print('保存:', out)
                save_status.set_text('saved: ' + os.path.basename(out))
                save_status.set_color('#1a7f37')
            except Exception as e:
                save_status.set_text('save failed: %s' % e)
                save_status.set_color('#b00020')
            fig.canvas.draw_idle()
        return f
    button_row(0.168, 0.030, [('Force', 'f'), ('Moment', 'm'), ('Both', 'b')], save_cb,
               hover='#bfe3bf')

    # =====================================================================
    #  6b) L/R summary（左右サマリ。端末と同じ数値を画面でも表示。--sides のとき）
    # =====================================================================
    card(0.054, 0.150)
    head(L + 0.006, 0.135, 'L/R summary')

    # 削除区間（砥石に当たっていない区間）。自動検出の結果を表示し、書き換え+Enter で手動指定、
    # 空欄+Enter で削除なし、auto で自動に戻す。統計・L/R summary も削除後の値で作り直す。
    _cuts_now = format_ranges(pstate.get('cuts') or [])
    tb_cut = TextBox(fig.add_axes([0.775, 0.124, 0.130, 0.022]), 'Cut [s] ',
                     initial=_cuts_now)
    tb_cut.text_disp.set_fontsize(8.5)
    tb_cut.label.set_fontsize(9)
    note(R - 0.006, 0.112, 'auto' if pstate.get('cut_spec', 'auto') == 'auto'
         else 'manual', size=7, ha='right')

    def _rerender_cuts(spec):
        st = getattr(fig, '_plotstate', None)
        if not st:
            return

        def _do():
            try:
                render_csv(fig, st['csv'], st['style'], st['contact'],
                           baseline_on=st['baseline_on'], with_panel=st['with_panel'],
                           air=st.get('air'), cuts=spec)
            except Exception as e:
                _show_drop_error(fig, str(e))
        try:
            timer = fig.canvas.new_timer(interval=10)

            def _cb():
                timer.stop()
                _do()
            timer.add_callback(_cb)
            fig._cut_timer = timer   # GC防止
            timer.start()
        except Exception:
            _do()

    def on_cut(text):
        if text.strip() == _cuts_now:
            return                    # 変更なし（フォーカスが外れただけ等）
        if text.strip().lower() == 'auto':
            _rerender_cuts('auto')
            return
        try:
            spec = parse_ranges(text)
        except ValueError as e:
            _show_drop_error(fig, str(e))
            return
        _rerender_cuts(spec)
    tb_cut.on_submit(on_cut); keep.append(tb_cut)
    b_cauto = Button(fig.add_axes([0.910, 0.124, 0.070, 0.022]), 'auto',
                     color=BTN_C, hovercolor=BTN_HOVER)
    b_cauto.label.set_fontsize(8.5)
    b_cauto.on_clicked(lambda _e: _rerender_cuts('auto')); keep.append(b_cauto)
    _side_txt = getattr(fig, '_side_summary_text', None)
    fig.text(L + 0.006, 0.108,
             _side_txt if _side_txt else '(shown in --sides / plot_sides mode)',
             fontsize=7.5 if _side_txt else 8, color=HEAD_C if _side_txt else SUB_C,
             ha='left', va='top', family='monospace' if _side_txt else None,
             linespacing=1.2)

    # =====================================================================
    #  7) Title（グラフのキャプション。画面表示のみ。保存画像には入らない）
    # =====================================================================
    card(0.008, 0.046)
    head(L + 0.006, 0.027, 'Title')
    tb_title = TextBox(fig.add_axes([0.700, 0.016, R - 0.006 - 0.700, 0.022]), '',
                       initial=fig._fml.get('title_text', '') if hasattr(fig, '_fml') else '')
    tb_title.text_disp.set_fontsize(8.5)
    tb_title.text_disp.set_clip_box(tb_title.ax.bbox)   # 長いタイトルが枠外にはみ出さない
    tb_title.text_disp.set_clip_on(True)

    def on_title(text):
        ax1.set_title(text, fontsize=S['title_fontsize'])
        ax1.title.set_visible(True)
        fig.canvas.draw_idle()
    tb_title.on_submit(on_title); keep.append(tb_title)

    fig._panel_widgets = keep
    return keep


def _report_cuts(spec, cut_list, removed, has_air):
    """削除区間を端末に表示する。"""
    if cut_list:
        print('非接触区間を削除 (%s): %s s  （%d 点。グラフ・統計とも対象外）'
              % ('自動' if spec == 'auto' else '手動', format_ranges(cut_list), removed))
    elif spec == 'auto' and not has_air:
        print('（非接触区間の自動削除は空運転CSVがあるときだけ。手動なら --cut 開始 終了）')


def _auto_title(path, s, baseline_note=''):
    """自動生成のタイトル文字列（ファイル名＋最大値＋長さ）。"""
    return '%s%s   |   max|F|=%.1fN  max|M|=%.2fN*m  (%.0fs)' % (
        os.path.basename(path), baseline_note, s['fmax'], s['mmax'], s['dur'])


def render_csv(fig, path, style, contact, baseline_on=False, with_panel=True, air=None,
               cuts='auto'):
    """CSV を検証して既存の図に描き直す（ドロップ・空運転差引トグルの共通処理）。

    baseline_on=True かつ近くに空運転CSV(air.csv)があれば、サイド別に空運転差引してから
    描く（重力/姿勢オフセット除去）。無効なCSVは ValueError を送出（呼び出し側でダイアログ）。
    air を与えるとそれを空運転CSVとして使う（ドロップされた air を優先するため）。
    cuts='auto' なら砥石に当たっていない区間（姿勢反転・退避）を空運転から自動で探して削除、
    [(a, b), ...] ならその区間を削除（手動指定）、[] なら削除しない。
    状態を fig._plotstate に保存し、ドロップ／トグルで再利用する。
    """
    d = load_and_validate(path)      # 無効なら例外
    here = os.path.dirname(os.path.abspath(__file__))
    if air and not os.path.isfile(air):
        air = None
    if not air:
        air = _find_air_csv([os.path.dirname(os.path.abspath(path)), here, os.getcwd(),
                             os.path.join(here, 'samples')])
    note, applied = '', False
    split = detect_flip_split(d)     # 差引前の生波形で左右の境界を検出
    base = load_log(air) if air else None
    if base and base['t_s']:
        # 空運転があれば、その重力段差を手本に反転を探す（接触段差と取り違えない）
        sg, _, _ = detect_flip_split_air(d, base)
        if sg is not None:
            split = sg
    cut_list = resolve_cuts(cuts, d, base)     # 差引前の生データで判定
    if baseline_on and base:
        if base['t_s']:
            for ln in apply_baseline_persides(d, base):
                print(ln)
            note, applied = ' [baseline-subtracted]', True
    _report_cuts(cuts, cut_list, cut_ranges(d, cut_list), bool(base and base['t_s']))
    if not d['t_s']:
        raise ValueError('削除区間でデータが全部消えました。Cut 欄を見直してください。')
    s = summarize(d)
    title = style['title'] if style.get('title') else _auto_title(path, s, note)
    # 旧パネルのウィジェットが canvas に残したコールバック(draw_event等)を先に外す。
    # 外さないと fig.clear() 後も古い CheckButtons 等が描画時に呼ばれてクラッシュする。
    for w in getattr(fig, '_panel_widgets', []):
        try:
            w.disconnect_events()
        except Exception:
            pass
    fig._panel_widgets = []
    make_figure(d, s, title, contact=contact, style=style, fig=fig, split=split)
    # 起動時と同じく、パネルを付ける前に全体PNGを保存し直す（ドロップ後も
    # <CSV名>.png が起動時の古いグラフのまま残らないように）。タイトルは入れない。
    save_base = os.path.splitext(path)[0] + ('_baselined' if applied else '')
    try:
        ax1 = fig._fml['ax1']
        _tv = ax1.title.get_visible()
        ax1.title.set_visible(False)
        fig.savefig(save_base + '.png', dpi=style['dpi'])
        ax1.title.set_visible(_tv)
        print('グラフを保存 :', save_base + '.png')
    except Exception as e:
        print('（グラフPNGの保存に失敗:', e, '）')
    fig._plotstate = dict(csv=path, style=style, contact=contact, air=air,
                          baseline_on=applied, with_panel=with_panel,
                          cut_spec=cuts, cuts=cut_list)
    if with_panel:
        fml = fig._fml
        add_control_panel(fig, fml['ax1'], fml['ax2'], fml['lines'], fml['leg'],
                          save_base=save_base, save_dpi=style['dpi'])
    try:
        fig.canvas.manager.set_window_title(
            'plot_force_log %s  -  %s' % (APP_VERSION, os.path.basename(path)))
    except Exception:
        pass
    fig.canvas.draw_idle()


def _looks_like_air(path):
    """ファイル名に 'air' を含めば空運転CSVとみなす（air.csv / air_1028.csv / air.csv.csv 等）。"""
    return 'air' in os.path.basename(path).lower()


def classify_csvs(paths):
    """CSVパス群を (研磨ログ, 空運転) に振り分ける。該当なしは None。

    1) ファイル名に 'air' を含むものを空運転、それ以外を研磨ログとする。
    2) 名前で決まらず2つ渡された場合は、最大|F|が小さい方を空運転とみなす
       （空運転は砥石に当てないので力が小さい）。
    """
    paths = [p for p in paths if p]
    air = [p for p in paths if _looks_like_air(p)]
    force = [p for p in paths if not _looks_like_air(p)]
    if not force and len(air) >= 2:
        force, air = air[:], []
    if not air and len(force) >= 2:
        def fmax(p):
            try:
                return max(load_log(p)['Fmag_N'] or [0.0])
            except Exception:
                return float('inf')
        force = sorted(force, key=fmax)
        air = [force.pop(0)]
    return (force[0] if force else None), (air[0] if air else None)


def handle_dropped(fig, paths, style, contact, with_panel):
    """ドロップされたCSV群（1つ／2つ）で図を描き直す。

    - 研磨ログ＋空運転を同時に → その2つで空運転差引して表示
    - 研磨ログだけ → 前にドロップした空運転があればそれを、無ければ近くの air.csv を使う
    - 空運転だけ → 今表示中の研磨ログにその空運転を差引して再表示
    """
    st = getattr(fig, '_plotstate', {})
    force, air = classify_csvs(paths)
    if air:
        try:
            load_and_validate(air)
        except ValueError as e:
            raise ValueError('空運転CSV: %s' % e)
        print('空運転CSVをドロップ:', air)
        baseline_on = True                     # 空運転を入れた＝差引したい
    else:
        air = st.get('air') if st.get('air_dropped') else None
        baseline_on = st.get('baseline_on', False) or bool(air)
    if not force:
        force = st.get('csv')
        if not force:
            raise ValueError('研磨ログ(force_log_*.csv)もドロップしてください。')
    # 研磨ログが変わらない（空運転だけ差し替え）なら手動の削除区間を引き継ぐ
    cuts = st.get('cut_spec', 'auto') if force == st.get('csv') else 'auto'
    render_csv(fig, force, style, contact, baseline_on=baseline_on,
               with_panel=with_panel, air=air, cuts=cuts)
    fig._plotstate['air_dropped'] = bool(air) and fig._plotstate.get('air') == air
    if baseline_on and not fig._plotstate.get('baseline_on'):
        print('（空運転CSVが見つからないため差引なしで表示）')


def _canvas_kind(fig):
    m = type(fig.canvas).__module__.lower()
    if 'qt' in m:
        return 'qt'
    if 'tk' in m:
        return 'tk'
    return 'other'


def _show_drop_error(fig, msg):
    """ドロップ失敗を GUI ダイアログで知らせる（バックエンドに合わせる）。"""
    print('ドロップ読み込みエラー:', ' '.join(msg.splitlines()))
    try:
        kind = _canvas_kind(fig)
        if kind == 'qt':
            from matplotlib.backends.qt_compat import QtWidgets
            QtWidgets.QMessageBox.warning(fig.canvas, 'CSVを表示できません', msg)
        elif kind == 'tk':
            import tkinter.messagebox as mb
            mb.showerror('CSVを表示できません', msg)
    except Exception as e:
        print('（エラーダイアログ表示に失敗:', e, '）')


def enable_drag_and_drop(fig, on_path):
    """グラフ領域への CSV ドラッグ&ドロップを有効にする。on_path([path, ...]) を呼ぶ。
    Qt バックエンド（Anaconda 既定）で動作。成功で True。"""
    kind = _canvas_kind(fig)
    if kind == 'qt':
        try:
            return _install_qt_dnd(fig, on_path)
        except Exception as e:
            print('ドラッグ&ドロップ初期化に失敗（無効化）:', e)
            return False
    print('（ドラッグ&ドロップは Qt バックエンドで有効です。今は %s。'
          'set MPLBACKEND=QtAgg で起動するか PyQt5 を導入してください）'
          % type(fig.canvas).__module__)
    return False


def _install_qt_dnd(fig, on_path):
    """Qt キャンバスにファイルドロップ用のイベントフィルタを取り付ける。"""
    from matplotlib.backends.qt_compat import QtCore
    canvas = fig.canvas
    QEvent = QtCore.QEvent
    ETy = getattr(QEvent, 'Type', QEvent)      # Qt6: QEvent.Type.*, Qt5: QEvent.*
    DRAG_ENTER = getattr(ETy, 'DragEnter')
    DRAG_MOVE = getattr(ETy, 'DragMove')
    DROP = getattr(ETy, 'Drop')

    class _DropFilter(QtCore.QObject):
        def eventFilter(self, obj, ev):
            # イベント処理中の例外を Qt(C++) 側へ漏らすとクラッシュしうるので必ず捕捉する
            try:
                t = ev.type()
                if t in (DRAG_ENTER, DRAG_MOVE):
                    md = ev.mimeData()
                    if md is not None and md.hasUrls():
                        ev.acceptProposedAction()
                        return True
                elif t == DROP:
                    md = ev.mimeData()
                    if md is not None and md.hasUrls():
                        urls = md.urls()
                        ev.acceptProposedAction()
                        files = [u.toLocalFile() for u in urls if u.isLocalFile()]
                        if files:
                            on_path(files)
                        return True
            except Exception as e:
                print('ドロップ処理でエラー:', e)
            return False

    canvas.setAcceptDrops(True)
    filt = _DropFilter(canvas)
    canvas.installEventFilter(filt)
    fig._dnd_filter = filt      # GC防止に参照を保持
    print('ヒント: グラフ上に force_log_*.csv と空運転CSV(air*.csv)をドラッグ&ドロップすると'
          '空運転差引したグラフを表示します（2つ同時・片方ずつ どちらでも可）。')
    return True


def _shade_contact(ax, t, fmag, thr, color='#F0C000', alpha=0.12):
    """|F|>=thr の連続区間を軽く塗る。塗ったパッチのリストを返す（表示ON/OFF用）。"""
    patches = []
    start = None
    for i in range(len(t)):
        on = fmag[i] >= thr
        if on and start is None:
            start = t[i]
        elif not on and start is not None:
            patches.append(ax.axvspan(start, t[i], color=color, alpha=alpha))
            start = None
    if start is not None:
        patches.append(ax.axvspan(start, t[-1], color=color, alpha=alpha))
    return patches


def _median(values):
    v = sorted(values)
    n = len(v)
    if n == 0:
        return 0.0
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def detect_segments(t, fmag, thr, min_dur=0.4, merge_gap=0.3):
    """|F|>=thr の接触区間を (start_i, end_i) のリストで返す。

    merge_gap 秒以下の短い途切れは1区間に連結し、min_dur 秒未満の区間は捨てる
    （砥石の噛み込みで一瞬だけ閾値を割る、といったノイズをまとめる）。
    """
    raw = []
    s = None
    for i in range(len(t)):
        on = fmag[i] >= thr
        if on and s is None:
            s = i
        elif not on and s is not None:
            raw.append([s, i - 1])
            s = None
    if s is not None:
        raw.append([s, len(t) - 1])
    # 近接区間を連結
    merged = []
    for seg in raw:
        if merged and t[seg[0]] - t[merged[-1][1]] <= merge_gap:
            merged[-1][1] = seg[1]
        else:
            merged.append(seg)
    return [(a, b) for a, b in merged if t[b] - t[a] >= min_dur]


def analyze_segments(d, thr):
    """接触区間の統計・空中ベースラインを算出して文字列で返す。"""
    t, F = d['t_s'], d['Fmag_N']
    segs = detect_segments(t, F, thr)
    # 空中（非接触）ベースライン: 閾値未満サンプルの |F| 中央値
    air = [F[i] for i in range(len(t)) if F[i] < thr]
    air_med = _median(air)
    lines = []
    lines.append('--- 接触区間の解析 (閾値 |F| >= %.1f N) ---' % thr)
    lines.append('空中ベースライン |F| 中央値 : %.2f N '
                 '（これが大きいと姿勢による重力オフセットの疑い）' % air_med)
    if not segs:
        lines.append('接触区間は検出されませんでした。')
        return lines, segs
    lines.append('%3s  %8s %8s %6s  %7s %7s  %7s  %8s' %
                 ('#', 't開始', 't終了', '継続s', '平均|F|', '最大|F|', '平均Fy', '平均Mx'))
    tot_contact = 0.0
    for k, (a, b) in enumerate(segs, 1):
        dur = t[b] - t[a]
        tot_contact += dur
        seg = range(a, b + 1)
        fm = [F[i] for i in seg]
        fy = [d['fy_N'][i] for i in seg]
        mx = [d['mx_Nm'][i] for i in seg]
        lines.append('%3d  %8.1f %8.1f %6.1f  %7.2f %7.2f  %7.2f  %8.3f' %
                     (k, t[a], t[b], dur, sum(fm) / len(fm), max(fm),
                      sum(fy) / len(fy), sum(mx) / len(mx)))
    span = (t[-1] - t[0]) or 1.0
    lines.append('接触区間 %d 個 / 合計接触 %.1f s (%.0f%%) / 空中 %.1f s' %
                 (len(segs), tot_contact, 100.0 * tot_contact / span, span - tot_contact))
    return lines, segs


def detect_flip_split(d, lo_frac=0.3, hi_frac=0.7, win_s=10.0, step_s=0.1, min_step=2.0):
    """J6反転（刃の裏返し）の時刻を、力ベクトルの重力段差から推定して返す。

    反転の前後で工具自重の向きがセンサ座標で変わり、(fx,fy,fz) の水準が数N跳ぶ。
    中央 lo..hi の範囲を step_s 刻みで走査し、「直前 win_s 秒の中央値」と「直後 win_s 秒の
    中央値」の差ベクトルが最大になる時刻を境界とする。中央値なので研磨の接触力（窓の半分未満）に
    引っ張られない。|F| の谷を探す detect_phase_split と違い、零点姿勢と同じ側が平坦
    （空運転の片側など）でも外れない。段差が min_step[N] 未満なら |F| の谷方式に戻す。
    """
    t = d['t_s']
    n = len(t)
    if n < 10:
        return None
    dur = (t[-1] - t[0]) or 1.0
    rate = n / dur
    w = max(1, int(rate * win_s))
    stride = max(1, int(rate * step_s))
    comps = ('fx_N', 'fy_N', 'fz_N')

    def med(col, a, b):
        v = sorted(col[a:b])
        return v[len(v) // 2]

    lo, hi = max(w, int(n * lo_frac)), min(n - w, int(n * hi_frac))
    best_i, best_v = None, -1.0
    for i in range(lo, hi, stride):
        v = sum((med(d[k], i, i + w) - med(d[k], i - w, i)) ** 2 for k in comps)
        if v > best_v:
            best_v, best_i = v, i
    if best_i is None or best_v ** 0.5 < min_step:
        return detect_phase_split(t, list(d['Fmag_N']))
    return t[best_i]


def _flip_step(d, i, w_before, w_after):
    """i の直前 w_before 点と直後 w_after 点の (fx,fy,fz) 中央値の差ベクトル。"""
    def med(col, a, b):
        v = sorted(col[a:b])
        return v[len(v) // 2]
    n = len(d['t_s'])
    a, b = max(0, i - w_before), min(n, i + w_after)
    return [med(d[k], i, b) - med(d[k], a, i) for k in ('fx_N', 'fy_N', 'fz_N')]


def detect_flip_split_air(d, base, win_s=10.0, step_s=0.1, min_side_s=1.0, tol=0.5):
    """空運転(base)の J6反転の重力段差ベクトルを手本に、研磨(d)の反転時刻を探す。

    重力は姿勢だけで決まるので、研磨でも反転の瞬間には空運転と同じ段差ベクトルが出る。
    研磨の接触力による段差は向き・大きさが違うので取り違えにくい。detect_flip_split と違い
    記録の端まで探す（窓は端で縮める）ので、片面の途中で記録が止まったログでも反転を拾える。
    空運転は接触が無いので従来の detect_flip_split で確実に取れる。
    戻り値: (研磨の反転時刻 or None, 空運転の反転時刻 or None, 診断文字列リスト)
    """
    sa = detect_flip_split(base)
    t = d['t_s']
    n = len(t)
    if sa is None or n < 10:
        return None, sa, []
    ta = base['t_s']
    rate_a = len(ta) / ((ta[-1] - ta[0]) or 1.0)
    ia = next((i for i, x in enumerate(ta) if x >= sa), len(ta) - 1)
    wa = max(1, int(rate_a * win_s))
    ref = _flip_step(base, ia, wa, wa)
    ref_mag = sum(x * x for x in ref) ** 0.5
    if ref_mag < 2.0:
        return None, sa, ['空運転の反転段差が小さすぎます(%.1fN)→空運転による反転検出は省略' % ref_mag]

    rate = n / ((t[-1] - t[0]) or 1.0)
    w = max(1, int(rate * win_s))
    w_min = max(1, int(rate * min_side_s))
    stride = max(1, int(rate * step_s))
    best_i, best_v = None, float('inf')
    for i in range(w_min, n - w_min, stride):
        step = _flip_step(d, i, min(w, i), min(w, n - i))
        v = sum((s - r) ** 2 for s, r in zip(step, ref)) ** 0.5
        if v < best_v:
            best_v, best_i = v, i
    if best_i is None or best_v > tol * ref_mag:
        return None, sa, ['空運転と同じ反転段差(|ΔF|=%.1fN)が研磨ログに見つかりません（最小残差%.1fN）'
                          % (ref_mag, best_v)]
    sg = t[best_i]
    notes = []
    # 反転後（または前）の記録が空運転より極端に短い＝記録が途中で止まった可能性
    dur_g = (sg - t[0], t[-1] - sg)
    dur_a = (sa - ta[0], ta[-1] - sa)
    for k, name in ((0, '前半'), (1, '後半')):
        if dur_a[k] > 0 and dur_g[k] < 0.5 * dur_a[k]:
            notes.append('⚠ 研磨ログの%sが %.1fs しかありません（空運転は %.1fs）。'
                         '記録が途中で止まった／始まりが遅れた可能性があります。'
                         % (name, dur_g[k], dur_a[k]))
    return sg, sa, notes


def detect_phase_split(t, F, lo_frac=0.35, hi_frac=0.65, win_s=1.0):
    """右(HaR)と左(HaL)の境目の時刻を推定して返す。

    kenma は HaR→HaL の順。境目は工程反転で力が谷になるので、中央 lo..hi の範囲で
    平滑化した |F| が最小になる時刻を境界とみなす。データが短ければ None。
    """
    n = len(t)
    if n < 10:
        return None
    dur = (t[-1] - t[0]) or 1.0
    rate = n / dur
    w = max(1, int(rate * win_s))
    ps = [0.0] * (n + 1)
    for i in range(n):
        ps[i + 1] = ps[i] + F[i]
    lo, hi = int(n * lo_frac), int(n * hi_frac)
    best_i, best_v = lo, float('inf')
    for i in range(lo, hi):
        a, b = max(0, i - w), min(n, i + w)
        v = (ps[b] - ps[a]) / (b - a)
        if v < best_v:
            best_v, best_i = v, i
    return t[best_i]


def side_summary(d, split, right_first=True):
    """境界 split で2分割し、右(HaR)/左(HaL)それぞれの |F| 統計を返す。

    差引後(=各サイドが自分のゼロ基準)の d に対して使うと、左右の接触力を直接比較できる。
    right_first=False のとき（研磨の順番を左先に変えた場合）は前後のラベルを入れ替える。
    戻り値: 文字列リスト
    """
    t, F = d['t_s'], d['Fmag_N']

    def stat(a, b):
        # F<=0 は自動ゼロで非活性(=非接触/反転区間)として0化した点なので集計から除く
        v = sorted(F[i] for i in range(len(t)) if a <= t[i] < b and F[i] > 0.0)
        if not v:
            return None
        n = len(v)
        return (n, sum(v) / n, v[n // 2], v[int(n * 0.9)], v[-1])

    first = stat(t[0], split)
    second = stat(split, t[-1])
    right, left = (first, second) if right_first else (second, first)
    out = ['--- 左右サマリ（境界 t=%.1fs で分割）---' % split,
           '%-10s %6s %7s %7s %7s %7s' % ('サイド', 'n', '平均', '中央', 'p90', '最大')]
    for name, s in (('右 HaR', right), ('左 HaL', left)):
        if s:
            out.append('%-10s %6d %7.2f %7.2f %7.2f %7.2f' %
                       (name, s[0], s[1], s[2], s[3], s[4]))
        else:
            out.append('%-10s (データ無し)' % name)
    if right and left and right[2] > 0:
        out.append('左/右 の中央値比 = %.2f 倍（1.0で左右均等）' % (left[2] / right[2]))
    return out


def side_summary_gui(d, split, right_first=True):
    """側別サマリを ASCII だけの1文字列で返す（matplotlib描画用）。

    グラフ上に重ねる用。日本語はmatplotlibの既定フォントで豆腐になるため英数字のみ。
    side_summary と同じ統計（>0のサンプルの n/平均/中央/p90/最大）を計算する。
    """
    t, F = d['t_s'], d['Fmag_N']

    def stat(a, b):
        v = sorted(F[i] for i in range(len(t)) if a <= t[i] < b and F[i] > 0.0)
        if not v:
            return None
        n = len(v)
        return (n, sum(v) / n, v[n // 2], v[int(n * 0.9)], v[-1])

    first, second = stat(t[0], split), stat(split, t[-1])
    right, left = (first, second) if right_first else (second, first)
    rows = ['L/R contact |F|   split t=%.1fs' % split,
            '       mean  med   p90   max     n']
    for nm, s in (('HaR', right), ('HaL', left)):
        rows.append('%-4s %5.2f %5.2f %5.2f %5.2f %5d'
                    % (nm, s[1], s[2], s[3], s[4], s[0]) if s else '%-4s  (no data)' % nm)
    if right and left and right[2] > 0:
        rows.append('L/R median ratio %.2f  (1.0=even)' % (left[2] / right[2]))
    return '\n'.join(rows)


def sides_overlay_text(d, split=None):
    """左右のGUI用ASCIIサマリ文字列を返す（不可なら None）。

    split は差引前の生波形で検出した境界を渡す（差引後は反転の重力段差が消えて検出が不安定）。
    省略時は d から自動検出。どちらが右かは SIDE_ORDER で決める。
    """
    if len(d['t_s']) < 20:
        return None
    if split is None:
        split = detect_flip_split(d)
    if split is None:
        return None
    return side_summary_gui(d, split, SIDE_ORDER == 'RL')


def auto_zero(d, active_thr=0.5, split=None, ref_frac=0.15):
    """空運転CSVなしで、各サイド(HaR/HaL)の重力オフセットを自分自身から推定して差し引く。

    Webツールの「工程ごと自動ゼロ」に相当。手順:
      1) |F|>=active_thr の活性区間（＝研磨で当たっている区間）を検出。
      2) 左右(HaR/HaL)に振り分け、各サイドの活性サンプルのうち |F| が小さい側 ref_frac を
         「そのサイドの非接触＝重力レベル」とみなし、各成分の平均をオフセットとする。
      3) 活性サンプルはそのオフセットを引く。非活性(反転/退避/開始前)は0にする。
    注意: 姿勢変化のリップルは残るので、精密には空運転差引(--baseline)が上。
          ただし砥石を動かさずボタンだけで左右ゼロ比較したいときに有効。
    戻り値: (d, split)
    """
    t, F = d['t_s'], d['Fmag_N']
    n = len(t)
    comps = ('fx_N', 'fy_N', 'fz_N', 'mx_Nm', 'my_Nm', 'mz_Nm')
    if split is None:
        split = detect_flip_split(d)
    segs = detect_segments(t, F, active_thr)
    if not segs:
        return d, split
    active = [False] * n
    sideR, sideL = [], []
    for a, b in segs:
        mid = 0.5 * (t[a] + t[b])
        is_r = (split is None) or ((mid < split) == (SIDE_ORDER == 'RL'))
        for i in range(a, b + 1):
            active[i] = True
            (sideR if is_r else sideL).append(i)

    def gravity(idxs):
        if not idxs:
            return None
        order = sorted(idxs, key=lambda i: F[i])
        ref = order[:max(1, int(len(order) * ref_frac))]
        return {k: sum(d[k][i] for i in ref) / len(ref) for k in comps}

    gR, gL = gravity(sideR), gravity(sideL)
    for i in range(n):
        if not active[i]:
            for k in comps:
                d[k][i] = 0.0
            d['Fmag_N'][i] = 0.0
            d['Mmag_Nm'][i] = 0.0
            continue
        g = gR if ((split is None) or ((t[i] < split) == (SIDE_ORDER == 'RL'))) else gL
        if g:
            for k in comps:
                d[k][i] -= g[k]
        fx, fy, fz = d['fx_N'][i], d['fy_N'][i], d['fz_N'][i]
        mx, my, mz = d['mx_Nm'][i], d['my_Nm'][i], d['mz_Nm'][i]
        d['Fmag_N'][i] = (fx * fx + fy * fy + fz * fz) ** 0.5
        d['Mmag_Nm'][i] = (mx * mx + my * my + mz * mz) ** 0.5
    return d, split


def main():
    ap = argparse.ArgumentParser(
        description='force_log_*.csv から力/モーメントの時系列グラフを作る')
    ap.add_argument('csv', nargs='*',
                    help='CSVファイル（省略時は最新の force_log_*.csv を自動選択）。'
                         '研磨ログと空運転(air*.csv)の2つを渡すと空運転差引で表示')
    ap.add_argument('--no-show', action='store_true',
                    help='画面表示せず PNG 保存のみ')
    ap.add_argument('--contact', type=float, default=None,
                    help='この[N]以上を加工区間として薄く塗る 例 3.0')
    ap.add_argument('--seg-thr', type=float, default=1.0,
                    help='接触区間の判定しきい値[N]（既定 1.0）。区間ごとの統計を端末に表示')
    ap.add_argument('--no-seg', action='store_true',
                    help='接触区間の解析（区間ごと統計）を表示しない')
    ap.add_argument('--baseline', metavar='AIR_CSV',
                    help='空運転CSVを時刻で差し引き、重力/姿勢オフセットを除去して表示')
    ap.add_argument('--baseline-shift', type=float, default=0.0,
                    help='空運転の時刻ズレ補正[s]（手動。--baseline-align 併用時は初期値として無視）')
    ap.add_argument('--baseline-align', action='store_true',
                    help='空運転との時刻ズレを波形(歯)の相互相関で自動整列してから差し引く（推奨）')
    ap.add_argument('--baseline-persides', action='store_true',
                    help='空運転を右/左の姿勢ブロックに分けてサイドごとに整列して差引（研磨の順番を変えても同じ空運転1本でOK）')
    ap.add_argument('--sides', action='store_true',
                    help='右(HaR)/左(HaL)を自動で分けて、各サイドの|F|統計を表示（左右の接触力比較）')
    ap.add_argument('--split', type=float, default=None,
                    help='左右の境界時刻[s]を手動指定（省略時は自動検出）')
    ap.add_argument('--auto-zero', action='store_true',
                    help='空運転CSVなしで各サイドの重力を自分自身から推定して差し引く（Webツールの工程ごと自動ゼロ相当）')
    ap.add_argument('--auto-baseline', action='store_true',
                    help='フォルダの air.csv(またはair.csv.csv)を自動で見つけてサイド別差引。無ければauto-zero。plot_sides.bat用')
    # --- 見た目（デザイン）の実行時オプション。恒久的に変えるなら STYLE か plot_config.json ---
    ap.add_argument('--title', help='グラフのタイトル文字列（既定は自動生成）')
    ap.add_argument('--xlim', nargs=2, type=float, metavar=('MIN', 'MAX'),
                    help='時間軸の表示範囲[s]（軸の見た目だけ。データは残る）例: --xlim 0 150')
    ap.add_argument('--trim', nargs=2, metavar=('MIN', 'MAX'),
                    help='この時刻[s]の範囲だけを残してデータ自体を切り詰める（グラフも'
                         '左右統計も対象外になる）。開放端は - を渡す。'
                         '例: 末尾の退避スパイクを消す→ --trim - 254')
    ap.add_argument('--cut', nargs=2, type=float, action='append', metavar=('MIN', 'MAX'),
                    help='この時刻範囲[s]を削除（途中の区間も可・複数回指定可）。'
                         '指定すると自動削除は使わない 例: --cut 107 123 --cut 222 236')
    ap.add_argument('--no-auto-cut', action='store_true',
                    help='砥石に当たっていない区間（姿勢反転・退避）の自動削除をしない')
    ap.add_argument('--ylim-force', nargs=2, type=float, metavar=('MIN', 'MAX'),
                    help='力[N]の縦軸範囲 例: --ylim-force -2 10')
    ap.add_argument('--ylim-moment', nargs=2, type=float, metavar=('MIN', 'MAX'),
                    help='モーメント[N*m]の縦軸範囲 例: --ylim-moment -1 1')
    ap.add_argument('--figsize', nargs=2, type=float, metavar=('W', 'H'),
                    help='図のサイズ(インチ) 例: --figsize 12 7')
    ap.add_argument('--dpi', type=float, help='PNG保存の解像度 例: --dpi 150')
    ap.add_argument('--panel', action='store_true',
                    help='グラフ画面に操作パネル(系列ON/OFF・範囲入力・配色ボタン)を常時表示')
    ap.add_argument('--save-split', action='store_true',
                    help='力とモーメントを別々のPNG(<名前>_force.png / _moment.png)にも保存')
    ap.add_argument('--raw', action='store_true',
                    help='空運転(air.csv)による自動補正を無効化して生データを表示')
    ap.add_argument('--order', choices=('RL', 'LR'), default=None,
                    help='研磨の順番。RL=右(HaR)→左(HaL)（既定, kenma）/ LR=左→右。'
                         '左右ラベルとサイド別差引の対応づけに使う')
    ap.add_argument('--air-order', choices=('RL', 'LR'), default=None,
                    help='空運転(air.csv)の順番（省略時は --order と同じ）。研磨と空運転で順番を変えたとき用')
    args = ap.parse_args()
    if args.order:
        global SIDE_ORDER
        SIDE_ORDER = args.order

    here = os.path.dirname(os.path.abspath(__file__))
    # 版の表示（端末の先頭）。この .py 自体の更新日時も出すので、git pull で
    # 最新に入れ替わったかがひと目で分かる（古い版なら日付・版番号が古いまま）。
    try:
        mtime = time.strftime('%Y-%m-%d %H:%M',
                              time.localtime(os.path.getmtime(__file__)))
    except OSError:
        mtime = '?'
    print('plot_force_log.py  version %s  （このファイル更新: %s）'
          % (APP_VERSION, mtime))
    # 記録CSVが無ければ、同梱の samples/ にあるサンプルCSVで開く（動作確認・見本用）。
    sample_dir = os.path.join(here, 'samples')
    cli_force, cli_air = classify_csvs(args.csv)
    if cli_air and not args.baseline and not args.raw:
        args.baseline = cli_air
        args.baseline_persides = True
    path = (cli_force or find_latest_csv(here) or find_latest_csv(os.getcwd())
            or find_latest_csv(sample_dir))
    if not path or not os.path.isfile(path):
        print('CSVが見つかりません。force_log_*.csv を作ってから実行してください。')
        print('（記録は  python force_moment_overlay.py --no-robodk --log ）')
        return 2
    if os.path.dirname(os.path.abspath(path)) == os.path.abspath(sample_dir):
        print('※ 記録CSVが無いので同梱のサンプルを開いています:', os.path.basename(path))

    # 空運転CSV(air.csv)を CSVと同じフォルダ / スクリプト / cwd / samples から探す
    air_dirs = [os.path.dirname(os.path.abspath(path)), here, os.getcwd(), sample_dir]
    air_found = args.baseline or _find_air_csv(air_dirs)
    # 自動補正: air.csv が見つかれば既定でON（--raw で無効化。明示指定があればそれを優先）
    if (not args.raw and not args.baseline and not args.auto_zero and air_found):
        args.auto_baseline = True

    # --auto-baseline: air.csv / air.csv.csv を探して自動設定（拡張子二重も許容）
    if args.auto_baseline and not args.baseline:
        if air_found:
            args.baseline = air_found
            args.baseline_persides = True
            print('空運転を自動検出:', air_found, '（空運転差引ON。--raw で無効化、パネルの Baseline で切替）')
        else:
            args.auto_zero = True
            print('air.csv が見つからないので --auto-zero にフォールバックします（精度は落ちます）。')
            print('  正確に見たい場合: 空運転CSVをこのフォルダに air.csv という名前で置いてください。')

    d = load_log(path)
    if not d['t_s']:
        print('データ行がありません:', path)
        return 2

    # --trim: 指定した時刻範囲の外をデータごと削除（グラフも左右統計も対象外になる）。
    # 末尾の退避スパイクや冒頭の突入スパイクなど「研磨でない山」を丸ごと除くのに使う。
    if args.trim:
        def _bound(s):
            s = s.strip()
            return None if s in ('', '-', 'auto', 'None') else float(s)
        tmin, tmax = _bound(args.trim[0]), _bound(args.trim[1])
        before = len(d['t_s'])
        n = crop_time(d, tmin, tmax)
        if n == 0:
            print('--trim の範囲にデータがありません（範囲を見直してください）:', args.trim)
            return 2
        print('データ切り詰め --trim %s〜%s s : %d→%d 点（%.1f〜%.1f s を採用）'
              % (args.trim[0], args.trim[1], before, n, d['t_s'][0], d['t_s'][-1]))

    # 左右の境界は「差引前の生波形」で検出（反転区間の重力段差でコントラストが強く確実）。
    # どちらが右かは研磨の順番（--order / SIDE_ORDER）で決める。
    split_t = None
    right_first = (SIDE_ORDER == 'RL')
    if args.sides:
        split_t = args.split if args.split is not None else detect_flip_split(d)
        if args.split is None and args.baseline and os.path.isfile(args.baseline):
            # 空運転があれば、その重力段差を手本に反転を探す（接触段差と取り違えない）
            sg, _, _ = detect_flip_split_air(d, load_log(args.baseline))
            if sg is not None:
                split_t = sg

    # 削除区間（非接触の姿勢反転・退避）を差引前の生データで決める
    if args.cut:
        cut_spec = [(min(a, b), max(a, b)) for a, b in args.cut]
    else:
        cut_spec = [] if args.no_auto_cut else 'auto'
    cut_base = (load_log(args.baseline)
                if args.baseline and os.path.isfile(args.baseline) else None)
    cut_list = resolve_cuts(cut_spec, d, cut_base)

    baseline_note = ''
    if args.baseline:
        if not os.path.isfile(args.baseline):
            print('空運転CSVが見つかりません:', args.baseline)
            return 2
        base = load_log(args.baseline)
        if not base['t_s']:
            print('空運転CSVにデータがありません:', args.baseline)
            return 2
        if args.baseline_persides:
            for ln in apply_baseline_persides(d, base, base_order=args.air_order):
                print(ln)
        else:
            shift = args.baseline_shift
            if args.baseline_align:
                shift, corr = estimate_baseline_shift(d, base)
                print('自動整列: 時刻シフト %.2f s（波形相関 %.3f）' % (shift, corr))
                if corr < 0.5:
                    print('  ※ 相関が低いです。開始タイミングが大きく違う/別プログラムの可能性。'
                          '--baseline-shift で手動調整も可。')
            apply_baseline(d, base, shift=shift)
            print('空運転を差し引きました:', os.path.basename(args.baseline),
                  '(shift=%.2fs)' % shift)
        baseline_note = ' [baseline-subtracted]'
    elif args.auto_zero:
        _, split_t = auto_zero(d, split=split_t)
        baseline_note = ' [auto-zeroed (no air-run)]'
        print('自動ゼロ: 各サイドの重力を自分自身から推定して差し引きました。')
        print('  ⚠ 砥石から離れず押しっぱなしの側（例: HaR）は、姿勢リップルを接触力と')
        print('     誤認して過大に出ます。正確な左右比較には --baseline（空運転）を使ってください。')

    _report_cuts(cut_spec, cut_list, cut_ranges(d, cut_list), bool(cut_base))
    if not d['t_s']:
        print('削除区間でデータが全部消えました（--cut を見直してください）。')
        return 2

    s = summarize(d)

    # 統計を端末に表示
    print('ファイル :', path)
    print('サンプル : %d 点 / %.1f 秒 (約 %.1f Hz)' % (s['n'], s['dur'], s['rate']))
    print('最大 |F| : %.2f N  (t=%.1fs)' % (s['fmax'], s['fmax_t']))
    print('最大 |M| : %.3f N*m (t=%.1fs)' % (s['mmax'], s['mmax_t']))
    print('平均 |F| : %.2f N' % s['fmean'])

    # 接触区間ごとの統計（研磨で「どこがどれだけ噛んだか」を数値で把握）
    if not args.no_seg:
        seg_lines, _ = analyze_segments(d, args.seg_thr)
        print()
        for ln in seg_lines:
            print(ln)

    # 左右サマリ（--sides）。差引後の d を使うと左右の真の接触力を直接比較できる。
    if args.sides:
        print()
        if split_t is None:
            print('左右の境界を自動検出できませんでした（--split 秒 で手動指定してください）。')
        else:
            if not right_first:
                print('（研磨順 LR＝左先：ラベルを左右入れ替えて表示）')
            for ln in side_summary(d, split_t, right_first=right_first):
                print(ln)
            if not args.baseline and not args.auto_zero:
                print('※ 重力未除去です。--baseline 空運転.csv（正確）か --auto-zero（簡易）を併用してください。')

    # デザイン設定を読み込み（plot_config.json → 実行時オプションの順で上書き）
    style = load_style(here)
    style['show_side_summary'] = bool(args.sides)   # 左右サマリをグラフに重ねる
    if args.xlim:
        style['xlim_min'], style['xlim_max'] = args.xlim
    if args.ylim_force:
        style['force_ylim_min'], style['force_ylim_max'] = args.ylim_force
    if args.ylim_moment:
        style['moment_ylim_min'], style['moment_ylim_max'] = args.ylim_moment
    if args.figsize:
        style['figsize_w'], style['figsize_h'] = args.figsize
    if args.dpi:
        style['dpi'] = args.dpi
    if args.title is not None:
        style['title'] = args.title

    try:
        import matplotlib
        if args.no_show:
            matplotlib.use('Agg')   # 画面なしでも保存できるように
        if style.get('font_family'):
            matplotlib.rcParams['font.family'] = style['font_family']
        import matplotlib.pyplot as plt
    except ImportError:
        print('matplotlib がありません。 pip install matplotlib を実行してください。')
        return 3

    # --contact 指定があればその値で、無ければ接触判定しきい値で加工区間を塗る
    shade_thr = args.contact if args.contact is not None else (
        None if args.no_seg else args.seg_thr)
    auto_title = '%s%s   |   max|F|=%.1fN  max|M|=%.2fN*m  (%.0fs)' % (
        os.path.basename(path), baseline_note, s['fmax'], s['mmax'], s['dur'])
    title = style['title'] if style.get('title') else auto_title
    fig, ax1, ax2, lines, leg = make_figure(d, s, title, contact=shade_thr, style=style,
                                            split=split_t)

    # ウィンドウのタイトルバーに版とファイル名を出す（画面上でのみ。保存PNGには入らない）
    try:
        fig.canvas.manager.set_window_title(
            'plot_force_log %s  -  %s' % (APP_VERSION, os.path.basename(path)))
    except Exception:
        pass

    # PNGは操作パネルを付ける前に保存（保存画像はパネル無しのきれいなグラフ）。
    # 保存画像にはタイトル（キャプション）を入れない（画面表示上は残す）。
    suffix = '_baselined' if args.baseline else ''
    base = os.path.splitext(path)[0] + suffix
    png = base + '.png'
    _title_vis = ax1.title.get_visible()
    ax1.title.set_visible(False)
    fig.savefig(png, dpi=style['dpi'])
    ax1.title.set_visible(_title_vis)
    print('グラフを保存 :', png)

    # 力/モーメントを別々のPNGにも保存（--save-split）
    if args.save_split:
        for axes, sfx in (([ax1], 'force'), ([ax2], 'moment')):
            out = save_axes_region(fig, axes, base + '_' + sfx + '.png', style['dpi'])
            print('個別保存    :', out)

    # ドロップ／Baselineトグルで再利用する状態を図に保存（空運転差引の現在ON/OFF等）
    fig._plotstate = dict(csv=path, style=style, contact=shade_thr, air=air_found,
                          baseline_on=bool(args.baseline), with_panel=args.panel,
                          air_dropped=bool(cli_air), cut_spec=cut_spec, cuts=cut_list)

    if not args.no_show:
        # グラフ領域への CSV ドラッグ&ドロップで差し替え表示（関係ないCSVはエラー表示）。
        # 研磨ログと空運転(air*.csv)を同時に落とすと空運転差引で表示。片方ずつでも可。
        # 直前の空運転差引ON/OFFはドロップ後も引き継ぐ。パネルより先に有効化（案内表示のため）。
        def _on_drop(dropped):
            try:
                handle_dropped(fig, dropped, style, shade_thr, args.panel)
            except Exception as e:
                _show_drop_error(fig, str(e))
        enable_drag_and_drop(fig, _on_drop)

        if args.panel:
            add_control_panel(fig, ax1, ax2, lines, leg,
                              save_base=base, save_dpi=style['dpi'])

        plt.show()
    return 0


if __name__ == '__main__':
    sys.exit(main())
