# -*- coding: utf-8 -*-
"""
RoboDK マクロ：LS 出力 → ストロークごとの傾き補正 → ロボットへ FTP 送信 を1回で行う

いつもの「kenma を右クリック →［プログラムをロボットに送る］」の代わりに、これを実行する。
  1) HaR / HaL の曲線追従プロジェクトを更新（パス再計算）
  2) HaR / HaL / kenma の LS を出力（保存先は ドキュメント\\RoboDK_tiltfix\\日時\\original）
  3) HaR.LS / HaL.LS の各ストロークを、砥石の幅方向の傾きが 0 になるように補正（ls_tilt_fix.py）
     → 同じフォルダの tilt_fixed\\ に書き出す。kenma.LS はそのまま
  4) 補正の結果（UFRAME・傾き・包丁位置）を表示して確認 →「はい」でロボットへ FTP 送信
     送信先は RoboDK のロボットの接続設定（IP・リモートパス・FTP ユーザ）をそのまま使う

使い方 :
  ・このファイルを RoboDK の画面にドラッグアンドドロップ → ツリーの項目をダブルクリックで実行
  ・初回だけ、RoboDK_riki フォルダ（ls_tilt_fix.py がある場所）を聞かれる。ステーションに保存される
  ・参照系の回転 P（Kenma-R / Kenma-L）は補正で打ち消されるので、0 に戻しておくのがおすすめ

注意 :
  ・ティーチペンダントで HaR / HaL / kenma を選択中だと上書きできないことがある。
    送信に失敗したら、TP で別のプログラムを選んでから再実行する
  ・「いいえ」を選ぶと送信しない（出力した LS はフォルダに残る）
"""

import datetime
import ftplib
import importlib
import os
import sys

PROG_MAIN = 'kenma'                 # メインプログラム名
PROGS_FIX = ('HaR', 'HaL')          # 傾き補正をかけるプログラム名（＝曲線追従プロジェクト名）
OFFSET_DEG = {'HaR': 0.0, 'HaL': 0.0}   # 補正後にわざと残す傾き [deg]（P と同じ向き）。通常 0
OUT_ROOT = os.path.join(os.path.expanduser('~'), 'Documents', 'RoboDK_tiltfix')
PARAM_REPO = 'LS_TILT_FIX_DIR'      # RoboDK_riki フォルダを覚えておくステーションパラメータ


def _import_robodk():
    try:
        from robolink import Robolink, ITEM_TYPE_PROGRAM, ITEM_TYPE_MACHINING, ITEM_TYPE_ROBOT, RUNMODE_MAKE_ROBOTPROG
    except ImportError:
        from robodk.robolink import (Robolink, ITEM_TYPE_PROGRAM, ITEM_TYPE_MACHINING, ITEM_TYPE_ROBOT,
                                     RUNMODE_MAKE_ROBOTPROG)
    return Robolink, ITEM_TYPE_PROGRAM, ITEM_TYPE_MACHINING, ITEM_TYPE_ROBOT, RUNMODE_MAKE_ROBOTPROG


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


def main():
    Robolink, ITEM_TYPE_PROGRAM, ITEM_TYPE_MACHINING, ITEM_TYPE_ROBOT, RUNMODE_MAKE_ROBOTPROG = _import_robodk()
    RDK = Robolink()
    try:
        tf = _load_tiltfix(RDK)
    except Exception as e:
        _show('傾き補正して送信', str(e), error=True)
        return 1

    progs = {}
    for name in PROGS_FIX + (PROG_MAIN,):
        it = RDK.Item(name, ITEM_TYPE_PROGRAM)
        if not it.Valid():
            _show('傾き補正して送信', 'プログラム「%s」が見つかりません。' % name, error=True)
            return 1
        progs[name] = it

    # 1) 曲線追従プロジェクトを更新
    for name in PROGS_FIX:
        proj = RDK.Item(name, ITEM_TYPE_MACHINING)
        if proj.Valid():
            proj.Update()

    # 2) LS 出力
    stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    orig_dir = os.path.join(OUT_ROOT, stamp, 'original')
    fix_dir = os.path.join(OUT_ROOT, stamp, 'tilt_fixed')
    os.makedirs(orig_dir, exist_ok=True)
    for name in PROGS_FIX + (PROG_MAIN,):
        # 区切りは「/」で渡す（末尾が「\」だとポストプロセッサの生成コードが壊れる：2026-12-11 の不具合）
        progs[name].MakeProgram(orig_dir.replace('\\', '/') + '/', RUNMODE_MAKE_ROBOTPROG)
        if not _find_ls(orig_dir, name):
            _show('傾き補正して送信', '%s.LS を出力できませんでした（%s）。' % (name, orig_dir), error=True)
            return 1

    # 3) 傾き補正
    lines = []
    send = []
    try:
        for name in PROGS_FIX:
            r = tf.fix_file(_find_ls(orig_dir, name), fix_dir, OFFSET_DEG.get(name, 0.0))
            lines.append(tf.summary(r))
            send.append(r['path'])
    except Exception as e:
        _show('傾き補正して送信', '傾き補正に失敗しました：\n%s\n\n送信は行いません。' % e, error=True)
        return 1
    main_ls = _find_ls(orig_dir, PROG_MAIN)
    send.append(main_ls)       # サブプログラムを先に、メインを最後に送る

    # 4) 確認して送信
    robot = progs[PROG_MAIN].getLink(ITEM_TYPE_ROBOT)
    ip, _port, remote_path, user, password = robot.ConnectionParams()
    msg = ('\n\n'.join(lines) +
           '\n\n送信するファイル: %s\n送信先: ロボット %s の %s\n保存先: %s\n\n'
           'UFRAME の X・Y・Z・W・R と包丁位置がいつもどおりか確認してください。\n送信しますか？'
           % (', '.join(os.path.basename(p) for p in send), ip, remote_path or '(既定)', os.path.join(OUT_ROOT, stamp)))
    print(msg)
    if not _ask_yes_no('傾き補正して送信', msg):
        _show('傾き補正して送信', '送信しませんでした。\n出力した LS は次のフォルダにあります：\n%s' % os.path.join(OUT_ROOT, stamp))
        return 0
    try:
        _ftp_send(ip, remote_path, user, password, send)
    except Exception as e:
        _show('傾き補正して送信',
              'FTP 送信に失敗しました：\n%s\n\nティーチペンダントで HaR / HaL / kenma を選択中なら、'
              '別のプログラムを選んでから再実行してください。' % e, error=True)
        return 1
    done = '送信しました（%s）。\n保存先: %s' % (', '.join(os.path.basename(p) for p in send), os.path.join(OUT_ROOT, stamp))
    print(done)
    RDK.ShowMessage(done.replace('\n', '<br>'), False)
    return 0


if __name__ == '__main__':
    sys.exit(main())
