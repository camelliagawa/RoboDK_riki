# -*- coding: utf-8 -*-
"""
押し込み深さ δ を RoboDK 上で数値入力するマクロ（CSV を作り直さずに δ を変える）

仕組み :
  HaR / HaL がそれぞれ専用の包丁ツール（例 blade-HaR / blade-HaL）を使っている前提で、
  そのツールの「立体を移動」（ジオメトリ位置）の Y と Rz を δ から計算して書き込む。
    Y  … その面の押し込みを刃長方向に一様に変える（＝アゴ δ）
    Rz … 刃元を支点に、刃先ほど押し込みを変える（＝切先 δ − アゴ δ）
  δ は生成器と同じく「＋＝深く」[mm]。δ=0 の基準は BASE_Y / BASE_RZ（両面共通の現行値）。

使い方 :
  1) RoboDK で包丁ツールを2つに複製し、HaR / HaL のプロジェクトに別々に割り当てる（下の TOOL_* と名前を合わせる）
  2) RoboDK のメニュー［プログラム］→［Python プログラムを追加］でこのファイルを読み込み、実行する
     （または RoboDK 起動中に  python robodk_push_delta.py ）
  3) ダイアログで各面のアゴ/切先 δ を入力 → OK。プロジェクトの更新（パス再計算）まで自動で行う
  4) LS を出力し、転送前に LS 逆算で包丁位置を確認する（handoff §0.3）

注意 :
  ・ツールを複製せず両面が同じツールのままだと、片面の δ がもう片面に逆向きに効く（プロジェクトのツールが違えば止める）
  ・プロジェクトのオフセット transl は触らない（transl とこの δ は足し算で効く）
  ・BLADE_LEN_MM は研磨ルートCSVの刃長（Y列の最大−最小）。包丁を変えたら見直す

そり量（包丁の厚み方向の曲がり）:
  ・ダイアログの「そり量」に、いま研ぐ包丁の切先の曲がり [mm] を入れる。＋＝HaL 側へ曲がっている
    （HaR 面を下にして平らな台に置くと切先が浮く向き）。曲がりの無い包丁は 0。
  ・入力するアゴ/切先 δ は「曲がりの無い包丁でのつもりの押し込み」。マクロが切先にだけ
    HaL は −そり量、HaR は ＋そり量 を足してツールに書き込む（HaL では切先が元から砥石へ
    そり量だけ近く、HaR では遠いため）。曲がりはアゴ 0 → 切先 そり量 の直線で近似する。
  ・そり量はステーションのパラメータ（PUSH_DELTA_SORI_MM）に保存され、次回の初期値になる。
  ・例：2026-12-09 のレシピ（切先が HaL 側へ約2mm曲がった包丁）は、そり量 2 のとき
    右 アゴ 0.85 / 切先 0.40、左 アゴ −1.25 / 切先 4.10 と入力すれば同じツール位置になる。
"""

import math
import sys

# =================== 設定（RoboDK 上の名前・基準値に合わせる）===================
TOOL_R = 'blade-HaR'          # HaR（右面）専用の包丁ツール名
TOOL_L = 'blade-HaL'          # HaL（左面）専用の包丁ツール名
PROJ_R = 'HaR'                # 曲線を辿るプロジェクト名（更新に使う）
PROJ_L = 'HaL'
BASE_Y  = -1.600              # δ=0 のときの「立体を移動」Y [mm]（2026-10-28 確定値）
BASE_RZ = -90.494             # δ=0 のときの「立体を移動」Rz [deg]
BLADE_LEN_MM = 179.8          # 刃長 [mm]（研磨ルートCSVの Y 範囲。アゴ=0 → 切先）
DELTA_WARN_MM = 3.0           # これを超える δ は確認を出す
SORI_PARAM = 'PUSH_DELTA_SORI_MM'   # そり量を保存するステーションパラメータ名
SORI_WARN_MM = 5.0            # これを超えるそり量は確認を出す
# ============================================================================

# 面ごとの「深く」の向き（ツールX方向の符号）。
# 右面の外向き法線＝ツール−X なので、包丁モデルを +X に寄せると深くなる。左面はその逆。
# 2026-10-28 実測：Y を負へ動かすと右面の刃元が浅くなった（handoff §0.3）。
DEEPER_SIGN = {'R': +1, 'L': -1}


# ---------- 数式（RoboDK 不要。単体で検算できる）----------

def edge_x(y, rz_deg, w_deg, s):
    """刃長位置 s [mm] の包丁中心面のツールX位置 [mm]（ジオメトリ Y, Rz, W から）。"""
    return y + math.cos(math.radians(rz_deg)) * math.cos(math.radians(w_deg)) * s


def delta_to_geom(side, heel, tip, w_deg, base_y=BASE_Y, base_rz=BASE_RZ, length=BLADE_LEN_MM):
    """面 side('R'/'L') のアゴ/切先 δ [mm] から「立体を移動」の (Y, Rz) を返す。"""
    sg = DEEPER_SIGN[side]
    x_heel = edge_x(base_y, base_rz, w_deg, 0.0) + sg * heel
    x_tip = edge_x(base_y, base_rz, w_deg, length) + sg * tip
    c = (x_tip - x_heel) / (length * math.cos(math.radians(w_deg)))
    if abs(c) > 0.2:
        raise ValueError('δ の差が大きすぎます（刃長に対して傾きが大きすぎる）')
    # Rz は −90° 付近の解を選ぶ（cos(Rz)=c, sin(Rz)<0）
    rz = -math.degrees(math.acos(c))
    return x_heel, rz


def sori_tip_adjust(side, sori):
    """そり量 sori [mm]（＋＝切先が HaL 側へ曲がる）に対する、面 side の切先 δ の補正量 [mm]。"""
    return -sori if side == 'L' else sori


def apply_sori(side, heel, tip, sori):
    """入力 δ（曲がりの無い包丁でのつもり）→ ツールに書き込む δ。アゴは変えない。"""
    return heel, tip + sori_tip_adjust(side, sori)


def remove_sori(side, heel, tip, sori):
    """apply_sori の逆（ツールの δ → 入力 δ。ダイアログの初期値用）。"""
    return heel, tip - sori_tip_adjust(side, sori)


def geom_to_delta(side, y, rz_deg, w_deg, base_y=BASE_Y, base_rz=BASE_RZ, length=BLADE_LEN_MM):
    """現在の (Y, Rz) から面 side のアゴ/切先 δ [mm] を逆算する（ダイアログの初期値用）。"""
    sg = DEEPER_SIGN[side]
    heel = sg * (edge_x(y, rz_deg, w_deg, 0.0) - edge_x(base_y, base_rz, w_deg, 0.0))
    tip = sg * (edge_x(y, rz_deg, w_deg, length) - edge_x(base_y, base_rz, w_deg, length))
    return heel, tip


# ---------- Fanuc XYZWPR ⇔ 4x4（RoboDK の Fanuc 表記: Rz(R)·Ry(P)·Rx(W)）----------

def fanuc_to_rows(x, y, z, w, p, r):
    a, b, c = math.radians(w), math.radians(p), math.radians(r)
    ca, sa, cb, sb, cc, sc = math.cos(a), math.sin(a), math.cos(b), math.sin(b), math.cos(c), math.sin(c)
    return [[cc * cb, cc * sb * sa - sc * ca, cc * sb * ca + sc * sa, x],
            [sc * cb, sc * sb * sa + cc * ca, sc * sb * ca - cc * sa, y],
            [-sb, cb * sa, cb * ca, z],
            [0.0, 0.0, 0.0, 1.0]]


def rows_to_fanuc(m):
    p = math.degrees(math.atan2(-m[2][0], math.hypot(m[0][0], m[1][0])))
    w = math.degrees(math.atan2(m[2][1], m[2][2]))
    r = math.degrees(math.atan2(m[1][0], m[0][0]))
    return [m[0][3], m[1][3], m[2][3], w, p, r]


# ---------- RoboDK 連携 ----------

def _import_robodk():
    try:
        from robolink import Robolink, ITEM_TYPE_TOOL, ITEM_TYPE_MACHINING   # RoboDK 同梱 Python
        from robodk import Mat
    except ImportError:
        from robodk.robolink import Robolink, ITEM_TYPE_TOOL, ITEM_TYPE_MACHINING   # pip install robodk
        from robodk.robomath import Mat
    return Robolink, ITEM_TYPE_TOOL, ITEM_TYPE_MACHINING, Mat


def _pose_rows(pose):
    return [[pose[i, j] for j in range(4)] for i in range(4)]


# ダイアログに出す入力時の注意
INPUT_NOTES = (
    '【入力時の注意】\n'
    '・δ（アゴ/切先）は「曲がりの無い包丁」のつもりの押し込み量。＋＝深く [mm]\n'
    '・そり量は、いま研ぐ包丁の切先の曲がり [mm]。HaR 面を下にして平らな台に置き、\n'
    '  切先が浮く量を測る（浮く＝＋＝HaL 側へ曲がっている）。曲がり無しは 0\n'
    '・そり量の分は切先にだけ自動で足す：HaL は −そり量、HaR は ＋そり量（アゴは変えない）\n'
    '・包丁を替えたら、そり量を測り直して入れ直す（前回の値が初期値に残っている）\n'
    '・一度に動かすのは 0.5〜1mm 程度まで。大きく変えるときは力の上限を付けて記録する\n'
    '・OK のあと LS を出力し、転送前に LS 逆算で包丁位置を確認する（引継書 §0.3）'
)


def ask_deltas(init, sori=0.0):
    """各面のアゴ/切先 δ とそり量を入力するダイアログ。init={'R':(h,t),'L':(h,t)}。キャンセルで None。
    戻り値は {'R':(h,t), 'L':(h,t), 'sori':mm, 'update':bool}。"""
    try:
        import tkinter as tk
    except ImportError:
        return _ask_console(init, sori)
    res = {}
    root = tk.Tk()
    root.title('押し込み δ（＋＝深く, mm）')
    tk.Label(root, text='δ は「立体を移動」の基準（Y %.3f / Rz %.3f）からの量' % (BASE_Y, BASE_RZ)).grid(
        row=0, column=0, columnspan=3, padx=8, pady=6)
    tk.Label(root, text='アゴ').grid(row=1, column=1)
    tk.Label(root, text='切先').grid(row=1, column=2)
    ents = {}
    for i, (side, label) in enumerate((('R', '右面 HaR'), ('L', '左面 HaL'))):
        tk.Label(root, text=label).grid(row=2 + i, column=0, padx=8, sticky='w')
        for j in range(2):
            e = tk.Entry(root, width=8, justify='right')
            e.insert(0, '%.2f' % init[side][j])
            e.grid(row=2 + i, column=1 + j, padx=4, pady=2)
            ents[side, j] = e
    tk.Label(root, text='そり量 [mm]').grid(row=4, column=0, padx=8, sticky='w')
    e_sori = tk.Entry(root, width=8, justify='right')
    e_sori.insert(0, '%.2f' % sori)
    e_sori.grid(row=4, column=1, padx=4, pady=2)
    tk.Label(root, text='＋＝切先が HaL 側へ曲がる（0＝曲がり無し）').grid(row=4, column=2, padx=4, sticky='w')

    # 書き込まれる切先 δ（そり補正後）をその場で表示する
    preview = tk.Label(root, text='', fg='#0050A0')
    preview.grid(row=5, column=0, columnspan=3, padx=8, pady=(4, 0), sticky='w')

    def refresh(_event=None):
        try:
            sv = float(e_sori.get())
            r_tip = apply_sori('R', 0.0, float(ents['R', 1].get()), sv)[1]
            l_tip = apply_sori('L', 0.0, float(ents['L', 1].get()), sv)[1]
            preview.config(text='→ ツールに書き込む切先 δ：右 HaR %+.2f ／ 左 HaL %+.2f mm（アゴは入力のまま）'
                                % (r_tip, l_tip), fg='#0050A0')
        except ValueError:
            preview.config(text='→ 数値を入力してください', fg='red')

    for e in list(ents.values()) + [e_sori]:
        e.bind('<KeyRelease>', refresh)
    refresh()

    tk.Label(root, text=INPUT_NOTES, justify='left', anchor='w', fg='#333333',
             relief='groove', padx=8, pady=6).grid(row=6, column=0, columnspan=3, padx=8, pady=6, sticky='we')
    upd = tk.BooleanVar(value=True)
    tk.Checkbutton(root, text='プロジェクトを更新（パス再計算）', variable=upd).grid(
        row=7, column=0, columnspan=3, pady=4)

    def ok():
        try:
            for side in ('R', 'L'):
                res[side] = (float(ents[side, 0].get()), float(ents[side, 1].get()))
            res['sori'] = float(e_sori.get())
        except ValueError:
            tk.Label(root, text='数値を入力してください', fg='red').grid(row=9, column=0, columnspan=3)
            res.clear()
            return
        res['update'] = upd.get()
        root.destroy()

    tk.Button(root, text='OK', width=10, command=ok).grid(row=8, column=1, pady=8)
    tk.Button(root, text='キャンセル', width=10, command=root.destroy).grid(row=8, column=2, pady=8)
    root.mainloop()
    return res or None


def _ask_console(init, sori=0.0):
    print(INPUT_NOTES)
    res = {}
    for side, label in (('R', '右面 HaR'), ('L', '左面 HaL')):
        vals = []
        for j, name in enumerate(('アゴ', '切先')):
            s = input('%s %s δ [mm] (現在 %.2f): ' % (label, name, init[side][j])).strip()
            vals.append(float(s) if s else init[side][j])
        res[side] = tuple(vals)
    s = input('そり量 [mm]（＋＝切先が HaL 側へ曲がる, 現在 %.2f）: ' % sori).strip()
    res['sori'] = float(s) if s else sori
    res['update'] = True
    return res


def _confirm(msg):
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk(); root.withdraw()
        ok = messagebox.askyesno('確認', msg)
        root.destroy()
        return ok
    except ImportError:
        return input(msg + ' [y/N]: ').strip().lower() == 'y'


def _get_sori(RDK):
    """ステーションに保存したそり量 [mm]。無ければ 0。"""
    try:
        v = RDK.getParam(SORI_PARAM)
        return float(v) if v not in (None, '') else 0.0
    except Exception:
        return 0.0


def _set_sori(RDK, sori):
    try:
        RDK.setParam(SORI_PARAM, '%.3f' % sori)
    except Exception:
        print('そり量をステーションに保存できませんでした（次回の初期値は 0 になります）')


def main():
    Robolink, ITEM_TYPE_TOOL, ITEM_TYPE_MACHINING, Mat = _import_robodk()
    RDK = Robolink()
    tools = {'R': RDK.Item(TOOL_R, ITEM_TYPE_TOOL), 'L': RDK.Item(TOOL_L, ITEM_TYPE_TOOL)}
    for side, name in (('R', TOOL_R), ('L', TOOL_L)):
        if not tools[side].Valid():
            RDK.ShowMessage('ツール「%s」が見つかりません。包丁ツールを複製して名前を合わせてください。' % name)
            return 1
    projs = {'R': RDK.Item(PROJ_R, ITEM_TYPE_MACHINING), 'L': RDK.Item(PROJ_L, ITEM_TYPE_MACHINING)}
    # 各プロジェクトが専用ツールを使っているか確認（同じツールを共有したままだと δ が反対面にも逆向きに効く）
    for side, tname in (('R', TOOL_R), ('L', TOOL_L)):
        try:
            used = projs[side].getLink(ITEM_TYPE_TOOL)
            if projs[side].Valid() and used.Valid() and used.Name() != tname:
                RDK.ShowMessage('プロジェクト「%s」のツールが「%s」です。「%s」に切り替えてから実行してください。'
                                % (projs[side].Name(), used.Name(), tname))
                return 1
        except Exception:
            pass   # 古い API で取得できない場合は確認を省略

    sori0 = _get_sori(RDK)
    cur = {s: rows_to_fanuc(_pose_rows(tools[s].GeometryPose())) for s in ('R', 'L')}
    init = {s: tuple(round(v, 3) + 0.0 for v in
                     remove_sori(s, *geom_to_delta(s, cur[s][1], cur[s][5], cur[s][3]), sori=sori0))
            for s in ('R', 'L')}
    ans = ask_deltas(init, sori0)
    if not ans:
        return 0
    sori = ans['sori']
    cmd = {s: apply_sori(s, ans[s][0], ans[s][1], sori) for s in ('R', 'L')}
    big = [v for s in ('R', 'L') for v in ans[s] + cmd[s] if abs(v) > DELTA_WARN_MM]
    if big and not _confirm('δ（そり補正後を含む）が %.1f mm を超えています。続けますか？' % DELTA_WARN_MM):
        return 0
    if abs(sori) > SORI_WARN_MM and not _confirm('そり量が %.1f mm を超えています。続けますか？' % SORI_WARN_MM):
        return 0

    lines = []
    for side in ('R', 'L'):
        x, y0, z, w, p, r0 = cur[side]
        heel, tip = ans[side]
        y, rz = delta_to_geom(side, cmd[side][0], cmd[side][1], w)
        tools[side].setGeometryPose(Mat(fanuc_to_rows(x, y, z, w, p, rz)))
        lines.append('%s: アゴ %+.2f / 切先 %+.2f mm（そり補正後の切先 %+.2f）→ Y %.3f / Rz %.3f' % (
            TOOL_R if side == 'R' else TOOL_L, heel, tip, cmd[side][1], y, rz))
        if ans['update'] and projs[side].Valid():
            projs[side].Update()
    _set_sori(RDK, sori)
    lines.insert(0, 'そり量 %+.2f mm（＋＝切先が HaL 側）' % sori)
    msg = '\n'.join(lines) + '\n\nLS を出力したら、転送前に包丁位置を確認してください。'
    print(msg)
    RDK.ShowMessage(msg.replace('\n', '<br>'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
