# -*- coding: utf-8 -*-
"""
RoboDK マクロ：LS 出力 → ストロークごとの傾き補正 → ロボットへ FTP 送信 を1回で行う

いつもの「kenma を右クリック →［プログラムをロボットに送る］」の代わりに、これを実行する。
  0) LS の保存先フォルダを聞く（毎回。初期位置は前回の保存先）
  1) HaR / HaL の曲線追従プロジェクトを更新（パス再計算）
  2) HaR / HaL / kenma の LS を出力（作業用：ドキュメント\\RoboDK_tiltfix\\日時\\）
  3) HaR.LS / HaL.LS の各ストロークを、砥石の幅方向の傾きが 0 になるように補正（ls_tilt_fix.py）
     → 選んだフォルダに 補正済み HaR.LS / HaL.LS と kenma.LS を保存（補正前は「補正前」フォルダ）
  4) 補正後の LS から RoboDK のプログラム「preview_tiltfix」を作る（自動では再生しない）
  5) 確認ダイアログ：補正の結果（UFRAME・傾き・包丁位置）を表示
     ［▶ RoboDK で再生する］で補正後の動きを何度でも再生 →［ロボットへ送信する］で FTP 送信
     送信先は RoboDK のロボットの接続設定（IP・リモートパス・FTP ユーザ）をそのまま使う

使い方 :
  ・このファイルを RoboDK の画面にドラッグアンドドロップ → ツリーの項目をダブルクリックで実行
  ・初回だけ、RoboDK_riki フォルダ（ls_tilt_fix.py がある場所）を聞かれる。ステーションに保存される
  ・参照系の回転 P（Kenma-R / Kenma-L）は補正で打ち消されるので、0 に戻しておくのがおすすめ

注意 :
  ・ティーチペンダントで HaR / HaL / kenma を選択中だと上書きできないことがある。
    送信に失敗したら、TP で別のプログラムを選んでから再実行する
  ・［送信しない］を押すと送信しない（LS は選んだフォルダに保存済み）
"""

import datetime
import ftplib
import importlib
import math
import os
import re
import shutil
import sys

PROG_MAIN = 'kenma'                 # メインプログラム名
PROGS_FIX = ('HaR', 'HaL')          # 傾き補正をかけるプログラム名（＝曲線追従プロジェクト名）
OFFSET_DEG = {'HaR': 0.0, 'HaL': 0.0}   # 面ごとにわざと残す傾き [deg]（P と同じ向き）。通常 0
PARAM_ADJ = 'LS_TILT_ADJ_%s'         # 面ごとの調整角（P 相当）を覚えておくパラメータ
# 調整角は各面の P と同じ向きの角度 [deg]。モデル上平行（0）でも砥石のカドに当たるときに使う。
# 実測（2026-12-11）: 左面 +0.8 で砥石全体に当たった。右面 −0.8 では刃先側のカドへの片当たりが強まった
# → 右面も ＋ 側が正しい向きと見られる。
OUT_ROOT = os.path.join(os.path.expanduser('~'), 'Documents', 'RoboDK_tiltfix')
PARAM_REPO = 'LS_TILT_FIX_DIR'      # RoboDK_riki フォルダを覚えておくステーションパラメータ
PARAM_SAVE = 'LS_TILT_FIX_SAVE_DIR'  # 前回の LS 保存先（次回の初期位置）
PREVIEW_PROG = 'preview_tiltfix'    # 補正後の動きを再生するプログラム名（毎回作り直す）
PREVIEW_FRAME = 'UF9_preview_%s'    # プレビュー用の参照系（LS の UFRAME[9] をそのまま再現）

JOINT_RE = re.compile(r'P\[(\d+)\]\{\s*GP1:[^}]*?J1=\s*([-\d.]+)[^}]*?J2=\s*([-\d.]+)[^}]*?J3=\s*([-\d.]+)'
                      r'[^}]*?J4=\s*([-\d.]+)[^}]*?J5=\s*([-\d.]+)[^}]*?J6=\s*([-\d.]+)', re.S)
CALL_RE = re.compile(r'^\s*\d+:\s*CALL\s+(\w+)', re.M)


def _import_robodk():
    try:
        from robolink import (Robolink, ITEM_TYPE_PROGRAM, ITEM_TYPE_MACHINING, ITEM_TYPE_ROBOT,
                              RUNMODE_MAKE_ROBOTPROG, ITEM_TYPE_FRAME, ITEM_TYPE_TOOL)
        from robodk import Mat
    except ImportError:
        from robodk.robolink import (Robolink, ITEM_TYPE_PROGRAM, ITEM_TYPE_MACHINING, ITEM_TYPE_ROBOT,
                                     RUNMODE_MAKE_ROBOTPROG, ITEM_TYPE_FRAME, ITEM_TYPE_TOOL)
        from robodk.robomath import Mat
    return dict(Robolink=Robolink, PROGRAM=ITEM_TYPE_PROGRAM, MACHINING=ITEM_TYPE_MACHINING, ROBOT=ITEM_TYPE_ROBOT,
                MAKE=RUNMODE_MAKE_ROBOTPROG, FRAME=ITEM_TYPE_FRAME, TOOL=ITEM_TYPE_TOOL, Mat=Mat)


def _fanuc_mat(Mat, x, y, z, w, p, r):
    """Fanuc XYZWPR（R = Rz(R)·Ry(P)·Rx(W)）→ RoboDK の Mat"""
    a, b, c = math.radians(w), math.radians(p), math.radians(r)
    ca, sa, cb, sb, cc, sc = math.cos(a), math.sin(a), math.cos(b), math.sin(b), math.cos(c), math.sin(c)
    return Mat([[cc * cb, cc * sb * sa - sc * ca, cc * sb * ca + sc * sa, x],
                [sc * cb, sc * sb * sa + cc * ca, sc * sb * ca - cc * sa, y],
                [-sb, cb * sa, cb * ca, z],
                [0.0, 0.0, 0.0, 1.0]])


def _ls_joints(text):
    pos = text.partition('/POS')[2]
    return {int(m.group(1)): [float(m.group(i)) for i in range(2, 8)] for m in JOINT_RE.finditer(pos)}


def _ls_utool(text):
    head = text.partition('UTOOL[9]')[0].split('UFRAME[9]')[-1]
    vals = dict((int(k), float(v)) for k, v in re.findall(r'PR\[9,(\d)\]=([-\d.]+)\s*;', head))
    return [vals.get(i, 0.0) for i in range(1, 7)]


def build_preview(RDK, K, tf, robot, ls_paths, main_ls):
    """補正後の LS を RoboDK のプログラム PREVIEW_PROG として作る（kenma の流れどおり）。"""
    Mat = K['Mat']
    old = RDK.Item(PREVIEW_PROG, K['PROGRAM'])
    if old.Valid() and old.Name() == PREVIEW_PROG:
        old.Delete()
    prog = RDK.AddProgram(PREVIEW_PROG, robot)
    base = robot.Parent()

    def add_sub(name):
        path = ls_paths[name]
        text, head, pos, moves, uf, pts = tf.read_ls(path)
        joints = _ls_joints(text)
        fr = RDK.Item(PREVIEW_FRAME % name, K['FRAME'])
        if not (fr.Valid() and fr.Name() == PREVIEW_FRAME % name):
            fr = RDK.AddFrame(PREVIEW_FRAME % name, base)
        fr.setPose(_fanuc_mat(Mat, *[uf.get(i, 0.0) for i in range(1, 7)]))
        prog.setPoseFrame(fr)
        proj = RDK.Item(name, K['MACHINING'])
        tool = proj.getLink(K['TOOL']) if proj.Valid() else None
        if tool is not None and tool.Valid():
            prog.setPoseTool(tool)
        else:
            prog.setPoseTool(_fanuc_mat(Mat, *_ls_utool(text)))
        last_v = None
        for kind, n, v, unit in moves:
            if n in pts:
                target = _fanuc_mat(Mat, *pts[n])
            elif n in joints:
                target = joints[n]
            else:
                continue
            if kind == 'L':
                if unit == 'mm/sec' and v != last_v:
                    prog.setSpeed(v)
                    last_v = v
                prog.MoveL(target)
            else:
                prog.MoveJ(target)

    with open(main_ls, 'rb') as f:
        main_text = f.read().decode('latin-1')
    main_joints = _ls_joints(main_text)
    mn = main_text.partition('/POS')[0]
    for line in mn.splitlines():
        m = re.match(r'^\s*\d+:\s*J\s+P\[(\d+)\]', line)
        if m and int(m.group(1)) in main_joints:
            prog.MoveJ(main_joints[int(m.group(1))])
            continue
        c = CALL_RE.match(line)
        if c and c.group(1) in ls_paths:
            add_sub(c.group(1))
    return prog


def _tk():
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    return root


def _ask_yes_no(title, msg):
    from tkinter import messagebox
    root = _tk()
    ok = messagebox.askyesno(title, msg, parent=root)
    root.destroy()
    return ok


def _show(title, msg, error=False):
    from tkinter import messagebox
    root = _tk()
    (messagebox.showerror if error else messagebox.showinfo)(title, msg, parent=root)
    root.destroy()


def _load_tiltfix(RDK):
    """ls_tilt_fix を読み込む。見つからなければ RoboDK_riki フォルダを選んでもらい、ステーションに覚える。"""
    cands = [os.path.dirname(os.path.abspath(__file__))]
    try:
        saved = RDK.getParam(PARAM_REPO)
        if saved:
            cands.insert(0, str(saved))
    except Exception:
        pass
    for d in cands:
        if os.path.isfile(os.path.join(d, 'ls_tilt_fix.py')):
            if d not in sys.path:
                sys.path.insert(0, d)
            return importlib.import_module('ls_tilt_fix')
    from tkinter import filedialog
    root = _tk()
    d = filedialog.askdirectory(parent=root, title='RoboDK_riki フォルダ（ls_tilt_fix.py がある場所）を選んでください')
    root.destroy()
    if not d or not os.path.isfile(os.path.join(d, 'ls_tilt_fix.py')):
        raise RuntimeError('ls_tilt_fix.py が見つかりません。RoboDK_riki フォルダを選んでください。')
    try:
        RDK.setParam(PARAM_REPO, d)
    except Exception:
        pass
    sys.path.insert(0, d)
    return importlib.import_module('ls_tilt_fix')


def _find_ls(folder, name):
    for f in os.listdir(folder):
        if f.lower() == (name + '.ls').lower():
            return os.path.join(folder, f)
    return None


def _ftp_send(ip, remote_path, user, password, files):
    ftp = ftplib.FTP()
    ftp.connect(ip, 21, timeout=15)
    ftp.login(user or 'anonymous', password or '')
    try:
        if remote_path:
            ftp.cwd(remote_path)
        for path in files:
            with open(path, 'rb') as f:
                ftp.storbinary('STOR ' + os.path.basename(path), f)
    finally:
        try:
            ftp.quit()
        except Exception:
            ftp.close()


def _ask_folder(RDK):
    """LS の保存先フォルダを毎回聞く。初期位置は前回の保存先（無ければステーションのフォルダ）。"""
    init = ''
    for key in (PARAM_SAVE, 'PATH_OPENSTATION'):
        try:
            v = RDK.getParam(key)
            if v and os.path.isdir(str(v)):
                init = str(v)
                break
        except Exception:
            pass
    from tkinter import filedialog
    root = _tk()
    d = filedialog.askdirectory(parent=root, initialdir=init or None,
                                title='LS（HaR / HaL / kenma）の保存先フォルダを選んでください')
    root.destroy()
    if not d:
        return None
    try:
        RDK.setParam(PARAM_SAVE, d)
    except Exception:
        pass
    return os.path.normpath(d)


PARAM_SET = 'LS_TILT_%s'      # 設定画面の各値を覚えておくパラメータ
PARAM_LOGDIR = 'LS_TILT_LOG_DIR'   # 前回の力のログのフォルダ


def _parse_list(text):
    vals = [float(x) for x in re.split(r'[,\s/]+', text.strip()) if x]
    if not vals:
        vals = [0.0]
    if len(vals) > 40 or any(abs(v) > 3.0 for v in vals):
        raise ValueError('追加押し込みは 40 個まで、各 ±3 mm まで')
    return vals


def _fmt_list(vals):
    return ', '.join('%.2f' % v for v in vals)


def _ask_adjust(RDK, tf_dir):
    """調整角・区間ごとの追加押し込み・目標荷重を1つの画面で聞く。dict、キャンセルで None。
    ［力のログから計算］で load_tune.py を使い、次の追加押し込みを計算して欄に入れる。"""
    import tkinter as tk
    from tkinter import filedialog

    def getp(key, dflt):
        try:
            v = RDK.getParam(PARAM_SET % key)
            if v in (None, '') and key.startswith('ang_'):
                v = RDK.getParam(PARAM_ADJ % key[4:])      # 旧パラメータ名から引き継ぐ
            return dflt if v in (None, '') else str(v)
        except Exception:
            return dflt

    root = tk.Tk()
    root.title('補正の設定')
    root.attributes('-topmost', True)
    ents = {}
    rows = (('ang_HaR', '右面 HaR  調整角 [°]（P 相当）', '0.00', 10),
            ('ang_HaL', '左面 HaL  調整角 [°]（P 相当）', '0.00', 10),
            ('push_HaR', '右面 HaR  追加押し込み [mm]（アゴ→切先、区間ごと）', '0', 70),
            ('push_HaL', '左面 HaL  追加押し込み [mm]（アゴ→切先、区間ごと）', '0', 70),
            ('target', '目標荷重 [N]（［力のログから計算］で使う）', '7.0', 10))
    for i, (key, label, dflt, w) in enumerate(rows):
        tk.Label(root, text=label, anchor='w').grid(row=i, column=0, sticky='w', padx=8, pady=3)
        e = tk.Entry(root, width=w)
        e.insert(0, getp(key, dflt))
        e.grid(row=i, column=1, sticky='w', padx=8, pady=3)
        ents[key] = e
    note = ('・調整角: 砥石の片方のカドに当たるときに使う（1回 0.5〜1.0° ずつ）\n'
            '・追加押し込み: 刃長を区間に分けた押し込みの上乗せ（＋＝深く、カンマ区切り、個数は自由。0 だけなら無し）。\n'
            '  姿勢は変えない平行移動なので、δ・調整角で合わせた平行は崩れない\n'
            '・［力のログから計算］: 今の設定で研いだ力のログと air.csv を選ぶと、目標荷重にそろえる次の値を欄に入れる\n'
            '  （1回の変化は 1 mm まで。切先側はしなるので数回かかることがある）')
    r0 = len(rows)
    tk.Label(root, text=note, justify='left', fg='#555').grid(row=r0, column=0, columnspan=2, sticky='w', padx=8, pady=6)
    rep = tk.Text(root, width=100, height=11, font=('MS Gothic', 9))
    rep.grid(row=r0 + 1, column=0, columnspan=2, padx=8)
    rep.insert('end', '（［力のログから計算］の結果がここに出ます）')
    msg = tk.Label(root, text='', fg='red')
    msg.grid(row=r0 + 2, column=0, columnspan=2)
    res = {}

    def read_vals():
        try:
            v = {'ang_HaR': float(ents['ang_HaR'].get()), 'ang_HaL': float(ents['ang_HaL'].get()),
                 'push_HaR': _parse_list(ents['push_HaR'].get()), 'push_HaL': _parse_list(ents['push_HaL'].get()),
                 'target': float(ents['target'].get())}
        except ValueError as e:
            msg.config(text='入力を確認してください: %s' % e)
            return None
        if abs(v['ang_HaR']) > 5 or abs(v['ang_HaL']) > 5:
            msg.config(text='調整角は ±5° まで')
            return None
        msg.config(text='')
        return v

    def calc():
        v = read_vals()
        if v is None:
            return
        try:
            if tf_dir not in sys.path:
                sys.path.insert(0, tf_dir)
            import load_tune
        except Exception as e:
            msg.config(text='load_tune.py が読めません（ls_tilt_fix.py と同じフォルダに置いてください）: %s' % e)
            return
        d0 = ''
        try:
            d0 = RDK.getParam(PARAM_LOGDIR) or ''
        except Exception:
            pass
        log = filedialog.askopenfilename(parent=root, title='今の設定で研いだ力のログ（force_log_*.csv）',
                                         initialdir=d0 or None, filetypes=[('CSV', '*.csv')])
        if not log:
            return
        air = filedialog.askopenfilename(parent=root, title='air.csv', initialdir=os.path.dirname(log),
                                         filetypes=[('CSV', '*.csv')])
        if not air:
            return
        try:
            RDK.setParam(PARAM_LOGDIR, os.path.dirname(log))
        except Exception:
            pass
        try:
            # 0 だけ（未使用）のときは既定の区間数で計算する
            pr = None if v['push_HaR'] == [0.0] else v['push_HaR']
            pl = None if v['push_HaL'] == [0.0] else v['push_HaL']
            if pr and pl and len(pr) != len(pl):
                raise ValueError('右面と左面の区間数が違います')
            n = len(pr or pl or [0] * load_tune.N_SECT)
            r = load_tune.analyze(log, air, v['target'], pr or [0.0] * n, pl or [0.0] * n)
        except Exception as e:
            msg.config(text='計算できませんでした: %s' % e)
            return
        for name in ('HaR', 'HaL'):
            ents['push_' + name].delete(0, 'end')
            ents['push_' + name].insert(0, _fmt_list(r['next'][name]))
        rep.delete('1.0', 'end')
        rep.insert('end', os.path.basename(log) + '\n' + load_tune.report(r) +
                   '\n→ 次の追加押し込みを欄に入れました。よければ［OK］')

    def ok():
        v = read_vals()
        if v is None:
            return
        res.update(v)
        root.destroy()

    bf = tk.Frame(root)
    bf.grid(row=r0 + 3, column=0, columnspan=2, pady=8)
    tk.Button(bf, text='力のログから計算…', width=18, command=calc).pack(side='left', padx=10)
    tk.Button(bf, text='OK', width=12, command=ok).pack(side='left', padx=10)
    tk.Button(bf, text='キャンセル', width=12, command=root.destroy).pack(side='left', padx=10)
    root.mainloop()
    if not res:
        return None
    for key, v in res.items():
        try:
            RDK.setParam(PARAM_SET % key, _fmt_list(v) if isinstance(v, list) else '%.3f' % v)
        except Exception:
            pass
    return res


def _confirm_dialog(msg, on_play):
    """確認ダイアログ。［再生する］は何度でも押せる。［送信する］で True、［送信しない］/× で False。"""
    import tkinter as tk
    res = {'send': False}
    root = tk.Tk()
    root.title('傾き補正して送信')
    root.attributes('-topmost', True)
    txt = tk.Text(root, width=92, height=min(34, msg.count('\n') + 2), wrap='word')
    txt.insert('1.0', msg)
    txt.config(state='disabled')
    txt.pack(padx=10, pady=(10, 4))
    status = tk.Label(root, text='', fg='#0050A0')
    status.pack(anchor='w', padx=10)
    bar = tk.Frame(root)
    bar.pack(pady=10)

    def play():
        try:
            on_play()
            status.config(text='RoboDK で再生を始めました（何度でも押せます）', fg='#0050A0')
        except Exception as e:      # noqa: BLE001
            status.config(text='再生できませんでした：%s' % e, fg='red')

    def send():
        res['send'] = True
        root.destroy()

    tk.Button(bar, text='▶ RoboDK で再生する', width=20, command=play).pack(side='left', padx=6)
    tk.Button(bar, text='ロボットへ送信する', width=18, command=send).pack(side='left', padx=6)
    tk.Button(bar, text='送信しない', width=12, command=root.destroy).pack(side='left', padx=6)
    root.mainloop()
    return res['send']


def main():
    K = _import_robodk()
    ITEM_TYPE_PROGRAM, ITEM_TYPE_MACHINING, ITEM_TYPE_ROBOT = K['PROGRAM'], K['MACHINING'], K['ROBOT']
    RUNMODE_MAKE_ROBOTPROG = K['MAKE']
    RDK = K['Robolink']()
    try:
        tf = _load_tiltfix(RDK)
    except Exception as e:
        _show('傾き補正して送信', str(e), error=True)
        return 1
    if not hasattr(tf, 'push_profile'):
        _show('傾き補正して送信', '読み込んだ ls_tilt_fix.py が古い版です（区間ごとの追加押し込みに未対応）。\n'
              '新しい ls_tilt_fix.py と load_tune.py に置き換えてください:\n' + str(getattr(tf, '__file__', '')), error=True)
        return 1

    progs = {}
    for name in PROGS_FIX + (PROG_MAIN,):
        it = RDK.Item(name, ITEM_TYPE_PROGRAM)
        if not it.Valid():
            _show('傾き補正して送信', 'プログラム「%s」が見つかりません。' % name, error=True)
            return 1
        progs[name] = it

    # 0) 保存先を聞く
    save_dir = _ask_folder(RDK)
    if not save_dir:
        return 0
    adj = _ask_adjust(RDK, os.path.dirname(os.path.abspath(tf.__file__)))
    if adj is None:
        return 0

    # 1) 曲線追従プロジェクトを更新
    for name in PROGS_FIX:
        proj = RDK.Item(name, ITEM_TYPE_MACHINING)
        if proj.Valid():
            proj.Update()

    # 2) LS 出力（作業用フォルダへ）
    work = os.path.join(OUT_ROOT, datetime.datetime.now().strftime('%Y%m%d_%H%M%S'))
    orig_dir = os.path.join(work, 'original')
    fix_dir = os.path.join(work, 'tilt_fixed')
    os.makedirs(orig_dir, exist_ok=True)
    for name in PROGS_FIX + (PROG_MAIN,):
        # 区切りは「/」で渡す（末尾が「\」だとポストプロセッサの生成コードが壊れる：2026-12-11 の不具合）
        progs[name].MakeProgram(orig_dir.replace('\\', '/') + '/', RUNMODE_MAKE_ROBOTPROG)
        if not _find_ls(orig_dir, name):
            _show('傾き補正して送信', '%s.LS を出力できませんでした（%s）。' % (name, orig_dir), error=True)
            return 1

    # 3) 傾き補正
    lines = []
    fixed = {}
    try:
        for name in PROGS_FIX:
            r = tf.fix_file(_find_ls(orig_dir, name), fix_dir, OFFSET_DEG.get(name, 0.0) + adj['ang_' + name],
                            adj['push_' + name])
            lines.append(tf.summary(r))
            fixed[name] = r['path']
    except Exception as e:
        _show('傾き補正して送信', '傾き補正に失敗しました：\n%s\n\n送信は行いません。' % e, error=True)
        return 1
    main_ls = _find_ls(orig_dir, PROG_MAIN)

    # 4) 保存先へコピー：補正済み HaR/HaL と kenma をそのまま、補正前は「補正前」フォルダへ
    before_dir = os.path.join(save_dir, '補正前')
    os.makedirs(before_dir, exist_ok=True)
    send = []
    for name in PROGS_FIX:
        dst = os.path.join(save_dir, os.path.basename(fixed[name]))
        shutil.copyfile(fixed[name], dst)
        shutil.copyfile(_find_ls(orig_dir, name), os.path.join(before_dir, os.path.basename(fixed[name])))
        send.append(dst)
    dst = os.path.join(save_dir, os.path.basename(main_ls))
    shutil.copyfile(main_ls, dst)
    send.append(dst)           # サブプログラムを先に、メインを最後に送る

    robot = progs[PROG_MAIN].getLink(ITEM_TYPE_ROBOT)

    # 5) 補正後の動きのプレビュー（再生はボタンで）
    pv = None
    preview_note = ('［▶ RoboDK で再生する］で、補正後の動き（プログラム「%s」）を RoboDK で再生できます。\n'
                    '動きを確認してから送信してください。\n\n' % PREVIEW_PROG)
    try:
        pv = build_preview(RDK, K, tf, robot, fixed, main_ls)
    except Exception as e:
        preview_note = '（補正後の動きのプレビューを作れませんでした：%s）\n\n' % e

    def play():
        if pv is None:
            raise RuntimeError('プレビューがありません')
        pv.RunProgram()

    # 6) 確認して送信
    ip, _port, remote_path, user, password = robot.ConnectionParams()
    msg = (preview_note + '調整角（P 相当）: 右面 HaR %+.2f° / 左面 HaL %+.2f°\n' % (adj['ang_HaR'], adj['ang_HaL']) +
           '追加押し込み [mm]（アゴ→切先）\n  右面: %s\n  左面: %s\n\n' % (_fmt_list(adj['push_HaR']), _fmt_list(adj['push_HaL'])) + '\n\n'.join(lines) +
           '\n\n保存先: %s（同名のファイルは上書き。補正前の HaR/HaL は「補正前」フォルダ）\n'
           '送信するファイル: %s\n送信先: ロボット %s の %s\n\n'
           'UFRAME の X・Y・Z・W・R と包丁位置がいつもどおりか確認してください。'
           % (save_dir, ', '.join(os.path.basename(p) for p in send), ip, remote_path or '(既定)'))
    print(msg)
    if not _confirm_dialog(msg, play):
        _show('傾き補正して送信', '送信しませんでした。\nLS は次のフォルダに保存してあります：\n%s' % save_dir)
        return 0
    try:
        _ftp_send(ip, remote_path, user, password, send)
    except Exception as e:
        _show('傾き補正して送信',
              'FTP 送信に失敗しました：\n%s\n\nティーチペンダントで HaR / HaL / kenma を選択中なら、'
              '別のプログラムを選んでから再実行してください。' % e, error=True)
        return 1
    done = '送信しました（%s）。\n保存先: %s' % (', '.join(os.path.basename(p) for p in send), save_dir)
    print(done)
    RDK.ShowMessage(done.replace('\n', '<br>'), False)
    return 0


if __name__ == '__main__':
    sys.exit(main())
