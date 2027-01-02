# -*- coding: utf-8 -*-
"""
이미지 인식 매크로 v2 - 회원가입 → 접속 → 캐릭터 생성 → 퀘스트
- [기본 시나리오 만들기]로 단계 틀을 만든 뒤, 각 단계에 버튼 이미지를 캡처해서 지정합니다.
- 아이디/비밀번호/캐릭터 이름은 반복마다 랜덤 생성, accounts.csv 에 기록됩니다.
- F10: 실행 / F8: 정지 / 마우스를 화면 왼쪽 위 끝으로 밀어도 정지
필요 패키지: pip install pynput mss opencv-python numpy
"""
import csv
import json
import os
import queue
import random
import re
import string
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

try:
    import cv2
    import mss
    import numpy as np
    from pynput import keyboard, mouse
except ImportError as e:
    _r = tk.Tk()
    _r.withdraw()
    messagebox.showerror("패키지 없음", f"{e}\n\n명령 프롬프트에서:\npip install pynput mss opencv-python numpy")
    sys.exit(1)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
IMG_DIR = os.path.join(BASE_DIR, "images")
ACCOUNTS_CSV = os.path.join(BASE_DIR, "accounts.csv")
APP_VERSION = "152.6"
# 은기사 마을까지 가는 튜토리얼(새 캐릭터·Lv1)은 게임이 바뀌어서(에스카로스 행정지구 시작) 임시로 막아 둠
#  → 시나리오2만: Lv1 계정·캐릭터 없는 계정은 건너뛰고, 시나리오2가 끝나도 새 계정 만들기(시나리오1)로 안 넘어감
TUTORIAL_BLOCKED = True
AUTO_HOLD = 2.5      # AUTO 불빛이 깜빡여도 이 시간 안에 한 번이라도 켜져 보였으면 '켜짐'
S2_LOG_CSV = os.path.join(BASE_DIR, "시나리오2_기록.csv")
# 접속기 기준 그림이 '접속기를 화면 왼쪽 위(0,0)에 뒀을 때' 있던 자리 → 접속기를 옮겨도 좌표 클릭이 따라감
LAUNCHER_REF = {"01_회원가입버튼.png": (141, 437), "s2_idlabel.png": (108, 198)}
SRV_REF_RELOAD = (442, 292)      # 접속기 '서버 온라인' 옆 ↻ (기준 위치)
SCENARIOS = [("시나리오1 · 새 계정 만들기", "시나리오.json"), ("시나리오2 · 기존 계정 다이아 모으기", "시나리오2.json")]
SCENE_DIR = os.path.join(BASE_DIR, "장면캡처")
os.makedirs(IMG_DIR, exist_ok=True)

STEP_NAMES = {
    "click": "이미지 클릭",
    "click_if": "있으면 클릭",
    "place_client": "새 창 위쪽 가운데로",
    "touch_new": "화면 터치 (새 창 확인 후)",
    "hud_lv_check": "레벨 다시 확인 (게임 화면)",
    "wait_img": "이미지 대기",
    "type_id": "아이디 입력",
    "type_pw": "비밀번호 입력",
    "type_name": "캐릭터명 입력",
    "type_text": "글자 입력",
    "key": "키 누르기",
    "sleep": "대기",
    "check_error": "에러면 다시",
    "clear": "칸 비우기",
    "click_pos": "좌표 클릭",
    "watch": "규칙 반복",
    "smart": "스마트 재생",
}
IMAGE_STEPS = ("click", "click_if", "wait_img")
ERROR_SLOTS = [  # (키, 설명, 필수)
    ("image", "에러 메시지 ('알 수 없는 에러입니다')", True),
    ("ok_image", "성공 표시 (입장하기 버튼)", True),
    ("dismiss_image", "에러창 닫기 버튼 (있으면)", False),
]


def lap_transform_steps(steps, geom=True):
    """노트북용: 규칙의 '찾는 범위'·'누르는 자리'를 노트북 화면(UI 1.25배)에 맞게 바꾼 복사본
    geom=False: 자리·범위는 그대로(게임 글자 1배일 때) 두고 받는 캐릭터(통장) 관련만 노트북 설정으로"""
    import copy as _cp
    info = lap_info()
    imgs = info.get("imgs", {})
    fixed = info.get("fixed", {})
    K = float(info.get("k", LAP_K))

    recv = info.get("recv", {})

    def spec(sp):
        if not isinstance(sp, dict):
            return
        if sp.get("image") in (recv.get("images") or []):
            # 노트북 다이아 받는 캐릭터(이름이 흰 글자) → 색 글자 비교 끄고 그 캐릭터 이름 그림으로
            sp["blue_text"] = False
            sp["threshold"] = float(recv.get("threshold", 0.75))
        if sp.get("dia_scale") and sp.get("image") in ("마_다이아.png", "마_다이아선택.png", "마_사용.png", "마_인벤.png"):
            # (소지품 30000 다이아 규칙 것만 — 다른 규칙의 '소지품 열려 있으면 안 함' 검사까지 넓히면 엉뚱한 데 맞아서 다 멈춤)
            # 소지품 30000 다이아 사용: 소지품 창은 글자 배율과 상관없이 1배일 수도 1.25배일 수도 있음
            # → 두 크기 다 대보고, 찾는 범위는 넉넉하게 (누르는 자리 거리는 그대로)
            sp["scales"] = [1.0, 0.97, 1.03, K, K * 0.97, K * 1.03]
            if sp.get("area"):
                a0, b0, a1, b1 = sp["area"]
                sp["area"] = [max(0, a0 - 140), max(66, b0 - 60), a1 + 120, b1 + 80]
            return
        if str(sp.get("image", "")).startswith("마_Choice"):
            # 노트북: 창 크기·게임 글자 배율이 계정마다 달라 데스크탑 '찾는 범위'가 빗나감
            # → 범위 없이 게임 창 전체에서 찾고, 1배·1.25배 둘 다 대봄 (상자는 거래창 소지품에만 보임)
            sp["area"] = None
            sp["scales"] = [1.0, K, K * 0.97, K * 1.03, 0.97, 1.03]
            sp["threshold"] = min(float(sp.get("threshold", 0.9)), 0.86)
            return
        if not geom:
            return
        if str(sp.get("image", "")).startswith("지_") and not imgs.get(sp.get("image", "")):
            # 지도 그림은 데스크탑(1배) 것만 있음 → 노트북 1.25배 화면에선 키워서 찾고, 범위·자리도 키움
            sp["scales"] = [K, K * 0.97, K * 1.03, 1.0]
            if sp.get("area"):
                sp["area"] = [int(v * K) for v in sp["area"]]
            for kk in ("offset_x", "offset_y"):
                if sp.get(kk):
                    sp[kk] = int(round(sp[kk] * K))
            return
        e = imgs.get(sp.get("image", ""))
        if e is None:
            if sp.get("image") == "규_기준_타이틀.png":
                key = f"{int(sp.get('offset_x', 0))},{int(sp.get('offset_y', 0))}"
                if key in fixed:
                    sp["offset_x"], sp["offset_y"] = fixed[key]
            return
        k = float(e.get("k", K))
        if sp.get("area"):
            if e.get("pc") and e.get("lap"):
                (px, py), (lx, ly) = e["pc"], e["lap"]
                a0, b0, a1, b1 = sp["area"]
                m = 4
                sp["area"] = [int((a0 - px) * k + lx) - m, int((b0 - py) * k + ly) - m,
                              int((a1 - px) * k + lx) + m, int((b1 - py) * k + ly) + m]
            else:
                sp["area"] = None
        for kk in ("offset_x", "offset_y"):
            if sp.get(kk):
                sp[kk] = int(round(sp[kk] * k))

    def rule(r):
        _t = r.get("target")
        if isinstance(_t, dict) and _t.get("image") in (recv.get("images") or []) and recv.get("click"):
            # 노트북 받는 캐릭터: 닉네임 아래 머리 쪽을 누름 (안 되면 조금 더 아래 몸)
            _o = recv["click"].get("fb" if "몸 위쪽" in r.get("memo", "") else "main")
            if _o:
                _t["offset_x"], _t["offset_y"] = int(_o[0]), int(_o[1])
            # 거래 메뉴가 다른 캐릭터 것으로 열려 있어도 받는 캐릭터를 눌러 선택을 바꿈
            # (메뉴 열림 = 그냥 안 누름 → 엉뚱한 캐릭터와 거래하던 문제)
            r["unless"] = [u for u in (r.get("unless") or [])
                           if u.get("image") not in ("s2_거래글자.png", "s2_거래글자2.png")]
            if recv.get("also_img"):
                # 이미 받는 캐릭터가 선택돼 있으면(위쪽 이름칸) 캐릭터를 또 누르지 않음
                r["unless"] = list(r.get("unless") or []) + [{
                    "image": recv["also_img"], "threshold": float(recv.get("also_thr", 0.8)),
                    "pos": None, "radius": 0, "offset_x": 0, "offset_y": 0}]
        _w = r.get("when")
        if isinstance(_w, dict) and _w.get("image") in (recv.get("drop_when") or []):
            r["lap_off"] = True    # 'ewfw' 글자로 찾는 규칙(선택 대상 목록·대상 이름칸) → 노트북 받는 캐릭터와 다름 → 안 씀
        if isinstance(r.get("also"), dict) and r["also"].get("image") in (recv.get("drop_also") or []):
            r["also"] = None       # 위쪽 대상 이름칸 확인은 'ewfw' 글자라 노트북 받는 캐릭터에는 안 맞음 → 생략
        if recv.get("also_img") and r.get("memo") in (recv.get("also_rules") or []):
            # 노트북: '선택 대상' 1번에 받는 캐릭터 이름이 있을 때만 거래 누름 (엉뚱한 캐릭터와 거래 방지)
            r["also"] = {"image": recv["also_img"], "threshold": float(recv.get("also_thr", 0.75)),
                         "pos": None, "radius": 0, "offset_x": 0, "offset_y": 0}
            r["also_grace"] = float(recv.get("also_grace", 8))
        for kk in ("when", "target", "also", "pause_need", "need"):
            spec(r.get(kk))
        for _sp in [r.get("when"), r.get("target")] + list(r.get("unless") or []):
            if isinstance(_sp, dict) and _sp.get("image") in (recv.get("images") or []):
                # 받는 캐릭터 이름: 게임 화면 전체에서 찾되, 아래 채팅 글자 칸은 지우고 찾음 (채팅에 같은 이름이 떠도 안 누름)
                _sp["area"] = list(recv.get("area") or [0, 40, 860, 500])
                _sp["mask"] = [list(m) for m in (recv.get("mask") or [[270, 325, 580, 420]])]
        if isinstance(_t, dict) and _t.get("image") in (recv.get("images") or []) and recv.get("walk"):
            # 받는 캐릭터가 멀리(화면 끝) 있으면 바로 누르지 않고 그쪽으로 한 걸음씩 다가감
            r["toward"] = dict(recv["walk"])
        for kk in ("unless", "pause_if"):
            for sp in r.get(kk) or []:
                spec(sp)
        for kk in (("blue_px", "gold_px_max") if geom else ()):
            if r.get(kk):
                v = r[kk]
                r[kk] = [int(round(x * K)) for x in v[:4]] + [int(round(v[4] * K * K))]

    out = []
    for st in steps:
        st = _cp.deepcopy(st)
        for grp in ("always", "assist"):
            for r in (st.get(grp) or {}).get("rules", []) or []:
                rule(r)
        for r in st.get("rules", []) or []:
            rule(r)
        if st.get("type") in IMAGE_STEPS or st.get("type") == "check_error":
            spec(st)
        out.append(st)
    return out


def step_images(s):
    """단계가 쓰는 이미지 목록: [(키, 파일명, 필수)]"""
    if s["type"] in IMAGE_STEPS:
        return [("image", s.get("image", ""), True)]
    if s["type"] == "check_error":
        return [(k, s.get(k, ""), req) for k, _, req in ERROR_SLOTS]
    if s["type"] == "smart":
        out = [(f"item{k}", it.get("image", ""), True) for k, it in enumerate(s.get("items", []))
               if it["type"] in IMAGE_STEPS]
        for n, rs in enumerate(smart_rule_sets(s)):
            for i, r in enumerate(rs):
                for k, sp in rule_specs(r):
                    out.append((f"set{n}_{i}_{k}", sp.get("image", ""), True))
        return out
    if s["type"] == "watch":
        out = []
        for i, r in enumerate(s.get("rules", [])):
            for k, sp in rule_specs(r):
                out.append((f"rule{i}_{k}", sp.get("image", ""), True))
        if s.get("end_image"):
            out.append(("end_image", s["end_image"], True))
        return out
    return []


# ---------- 규칙 반복: 규칙 = [보이면] + [누를 것] + [건너뜀...] ----------
def spec(image="", threshold=0.8):
    return {"image": image, "threshold": threshold, "pos": None, "radius": 0, "offset_x": 0, "offset_y": 0}


def norm_rule(r):
    """예전 형식(image 하나) → 새 형식으로"""
    if "when" not in r:
        w = None
        if "image" in r:
            w = spec(r.get("image", ""), r.get("threshold", 0.8))
            for k in ("pos", "radius", "offset_x", "offset_y"):
                if k in r:
                    w[k] = r[k]
        r["when"] = w
    r.setdefault("target", None)
    r.setdefault("unless", [])
    r.setdefault("use_click_at", False)
    r.setdefault("click_at", None)
    r.setdefault("hold_key", "")
    r.setdefault("hold_sec", 1.0)
    r.setdefault("clicks", 1)
    r.setdefault("cooldown", 1.5)
    r.setdefault("finish", False)
    r.setdefault("memo", "")
    r.setdefault("max_tries", 0)          # 이 횟수만큼 눌러도 진행 안 되면
    r.setdefault("fallback_at", None)     # → 이 좌표를 눌러 이동
    r.setdefault("fallback_use_walk", False)  # (또는 같은 조건의 '걷기' 규칙 좌표 사용)
    r.setdefault("fallback_times", 2)
    r.setdefault("max_fires", 0)       # 0 = 무제한 (예: 뽑기는 1)
    r.setdefault("after_rule", "")     # 이 이름의 규칙이 먼저 실행된 뒤에만
    for k in ("image", "threshold", "pos", "radius", "offset_x", "offset_y"):
        r.pop(k, None)
    return r


def rule_specs(r):
    norm_rule(r)
    out = []
    if r["when"]:
        out.append(("when", r["when"]))
    if r["target"]:
        out.append(("target", r["target"]))
    out += [(f"unless{j}", u) for j, u in enumerate(r["unless"])]
    return out


def rule_missing(r):
    norm_rule(r)
    miss = [k for k, sp in rule_specs(r) if not img_exists(sp.get("image", ""))]
    if r["use_click_at"] and not r["click_at"]:
        miss.append("좌표")
    if r["max_tries"] > 0 and not r["fallback_at"] and not r["fallback_use_walk"]:
        miss.append("막히면 이동 좌표")
    return miss


def rule_ready(r, templates):
    """그림이 다 있는 규칙만 실행 (없는 건 건너뜀)"""
    for _, sp in rule_specs(r):
        if sp.get("image", "") not in templates:
            return False
    if r.get("use_click_at") and not r.get("click_at"):
        return False
    return True


def new_rule(memo, when="", target=None, unless=(), click_at=False, cooldown=1.5, clicks=1, finish=False,
             when_thr=0.8):
    return {"memo": memo, "when": spec(when, when_thr) if when is not None else None,
            "target": spec(target) if target else None, "unless": [spec(u) for u in unless],
            "use_click_at": click_at, "click_at": None, "hold_key": "", "hold_sec": 1.0,
            "clicks": clicks, "cooldown": cooldown, "finish": finish}


def default_assist():
    """스마트 재생이 막혔을 때 쓰는 도움 규칙 (다음 동작이 한참 안 보일 때만)"""
    return {"memo": "막혔을 때 도움 규칙", "after": 8.0,
            "rules": [new_rule("'퀘스트 지역으로 이동하시겠습니까?' → 확인", "규_이동확인문구.png", cooldown=2),
                      new_rule("퀘스트가 [완료] 아니면 → 첫 줄 한 번 더 클릭", "규_퀘스트탭.png",
                               unless=["규_완료.png", "규_대화끝내기.png"], cooldown=15)]}


def default_always():
    """스마트 재생 중 '보이면 바로' 처리하는 규칙 (막힘과 상관없이)"""
    return {"memo": "항상 규칙",
            "rules": [new_rule("'퀘스트 버튼을 눌러주세요' → 퀘스트 [메인] 클릭", "규_퀘스트버튼안내.png",
                               target="규_메인.png", cooldown=3)]}


def smart_rule_sets(s):
    return [(s.get("always") or {}).get("rules", []), (s.get("assist") or {}).get("rules", [])]


def new_watch():
    return {"type": "watch", "memo": "퀘스트 진행 (규칙 반복)",
            "rules": [new_rule("대화 끝내기 → 클릭", "규_대화끝내기.png"),
                      new_rule("퀘스트 첫 줄 [완료] → 그 줄 클릭", "규_완료.png")],
            "end_image": "", "max_minutes": 30, "idle_seconds": 90, "after_click": 0.8}


# ---------- 기본 시나리오 ----------
def img(memo, image, t="click", timeout=20, threshold=0.85):
    return {"type": t, "memo": memo, "image": image, "timeout": timeout,
            "threshold": threshold, "clicks": 1, "offset_x": 0, "offset_y": 0}


# 캡처가 막힌 창(회원가입/로그인) 안의 단계 → 좌표 클릭으로 바꿀 대상
PROTECTED_TO_POS = {
    "02_가입_아이디칸.png": "가입창 아이디 칸",
    "03_가입_비밀번호칸.png": "가입창 비밀번호 칸",
    "03b_가입_비밀번호확인칸.png": "가입창 비밀번호 확인 칸",
    "04_가입하기버튼.png": "가입하기 버튼",
    "06_로그인_아이디칸.png": "로그인 아이디 칸",
    "07_로그인_비밀번호칸.png": "로그인 비밀번호 칸",
    "08_접속하기버튼.png": "접속하기·게임 추가 실행 버튼",
}


def pos_step(memo):
    return {"type": "click_pos", "x": None, "y": None, "clicks": 1, "memo": memo}


def pos_missing(s):
    return s["type"] == "click_pos" and (s.get("x") is None or s.get("y") is None)


CLEAR = {"type": "clear", "memo": "남아있는 내용 전체 삭제", "count": 30}

DEFAULT_SCENARIO = [
    img("회원가입 버튼", "01_회원가입버튼.png", timeout=60),
    {"type": "sleep", "seconds": 1.5, "memo": "회원가입 창 뜨는 시간"},
    pos_step("가입창 아이디 칸"),
    CLEAR,
    {"type": "type_id", "memo": "랜덤 아이디"},
    pos_step("가입창 비밀번호 칸"),
    CLEAR,
    {"type": "type_pw", "memo": "랜덤 비밀번호"},
    pos_step("가입창 비밀번호 확인 칸"),
    CLEAR,
    {"type": "type_pw", "memo": "비밀번호 확인 (같은 값)"},
    pos_step("가입하기 버튼"),
    {"type": "sleep", "seconds": 2.0, "memo": "가입 처리 기다림"},
    {"type": "key", "key": "enter", "memo": "가입완료 팝업 닫기 (없으면 이 단계 삭제)"},
    pos_step("로그인 아이디 칸"),
    CLEAR,
    {"type": "type_id", "memo": "방금 만든 아이디"},
    pos_step("로그인 비밀번호 칸"),
    CLEAR,
    {"type": "type_pw", "memo": "방금 만든 비밀번호"},
    pos_step("접속하기·게임 추가 실행 버튼"),
    img("'화면을 터치해주세요' 글자", "09_화면터치.png", timeout=180, threshold=0.75),
    img("우측 상단 메뉴(≡) 버튼", "14a_메뉴.png", timeout=30),
    img("게임 해상도", "14b_게임해상도.png"),
    img("1280 x 720", "14c_1280x720.png"),
    img("저장", "14d_저장.png"),
    img("사신 선택", "11_사신.png", timeout=60),
    img("확인 버튼", "12_확인버튼.png"),
    img("캐릭터 이름 칸", "13_캐릭터이름칸.png"),
    CLEAR,
    {"type": "type_name", "memo": "랜덤 캐릭터명 (한글)"},
    img("캐릭터명 확인 버튼", "13b_캐릭터명_확인.png"),
    {"type": "check_error", "memo": "이름 생성 실패면 새 이름으로 다시",
     "image": "13c_에러메시지.png", "ok_image": "14e_입장하기_720.png",
     "dismiss_image": "13d_에러_닫기.png", "goto_image": "13_캐릭터이름칸.png",
     "timeout": 20, "threshold": 0.85, "max_retries": 10},
    img("입장하기 버튼", "14e_입장하기_720.png", timeout=30),
    img("[퀘스트] 첫 퀘스트 버튼 — 실제 진행에 맞게 수정/추가", "15_퀘스트.png", timeout=120),
]


# ---------- 랜덤 생성 ----------
# ---------- accounts.csv: 레벨 + 날짜별 출석(Y/N) ----------
ACC_BASE = ["생성시각", "아이디", "비밀번호", "캐릭터명", "결과", "레벨", "마지막접속"]
_ACC_LOCK = threading.Lock()


def _today_col():
    # 게임 하루는 오전 5시에 바뀜 → 새벽 0~5시는 아직 '어제' 칸
    return time.strftime("%m/%d", time.localtime(game_day_start()))


def acc_table_load():
    """accounts.csv → (머리줄, 줄들). 예전 형식(5칸)도 '레벨' 칸을 붙여서 맞춤"""
    if not os.path.exists(ACCOUNTS_CSV):
        return list(ACC_BASE), []
    with open(ACCOUNTS_CSV, encoding="utf-8-sig") as f:
        rows = [r for r in csv.reader(f) if r and any(c.strip() for c in r)]
    if not rows:
        return list(ACC_BASE), []
    if rows[0][:2] == ["생성시각", "아이디"]:
        head, body = rows[0], rows[1:]
    else:
        head, body = list(ACC_BASE[:5]), rows
    if len(head) < 6 or head[5] != "레벨":
        head = head[:5] + ["레벨"] + head[5:]
        body = [(r + [""] * 5)[:5] + [""] + r[5:] for r in body]
    if len(head) < 7 or head[6] != "마지막접속":
        head = head[:6] + ["마지막접속"] + head[6:]
        body = [(r + [""] * 6)[:6] + [""] + r[6:] for r in body]
    # 엑셀로 열었다 저장하면 날짜 칸 이름이 '12월 25일'로 바뀜 → '12/25'로 되돌림 (안 그러면 오늘 칸을 못 찾음)
    import re as _re
    for _i, _h in enumerate(head):
        _m = _re.match(r"^\s*(\d{1,2})월\s*(\d{1,2})일\s*$", _h or "")
        if _m:
            head[_i] = f"{int(_m.group(1)):02d}/{int(_m.group(2)):02d}"
    body = [r + [""] * (len(head) - len(r)) for r in body]
    # 같은 이름 칸이 두 개(엑셀 '12월 25일' + 매크로 '12/25') → 하나로 합침 (하나라도 Y면 Y)
    if len(set(head)) != len(head):
        keep_i, seen = [], {}
        for _i, _h in enumerate(head):
            if _h in seen:
                j = seen[_h]
                for r in body:
                    if str(r[_i]).strip().upper() == "Y" or not str(r[j]).strip():
                        r[j] = r[_i]
            else:
                seen[_h] = _i
                keep_i.append(_i)
        head = [head[i] for i in keep_i]
        body = [[r[i] for i in keep_i] for r in body]
    return head, _acc_merge(head, body)


def _acc_merge(head, body):
    """같은 아이디 줄이 여러 개면 한 줄로 합침
    (생성시각 = 처음 것 / 비번·캐릭터명·결과·레벨 = 마지막에 적힌 것 / 마지막접속 = 제일 늦은 것 / 날짜 칸 = 하나라도 Y면 Y)"""
    out, idx = [], {}
    for r in body:
        k = r[1].strip()
        if not k or k not in idx:
            if k:
                idx[k] = len(out)
            out.append(list(r))
            continue
        m = out[idx[k]]
        for c in (2, 3, 4, 5):
            if r[c].strip():
                m[c] = r[c]
        if _parse_ts(r[6]) > _parse_ts(m[6]):
            m[6] = r[6]
        for c in range(7, len(head)):
            if head[c] in ("유효", "순번", "담당"):
                if r[c]:
                    m[c] = r[c]
            elif r[c] == "Y":
                m[c] = "Y"
    return out


def _signup_step_no(steps=None):
    """'가입하기' 버튼 누르는 단계 번호 (1부터) / 모르면 11"""
    for i, st in enumerate(steps or []):
        m = st.get("memo", "")
        if "가입하기" in m and "접속" not in m:
            return i + 1
    return 11


def _signup_not_done(result, steps=None):
    """결과 글에서 '가입하기'까지 못 간 게 확실하면 True (완료·레벨 있는 건 False)"""
    if not result or "완료" in result:
        return False
    nums = [int(x) for x in re.findall(r"(\d+)단계", result)]
    if not nums:
        return False
    last = nums[-1]
    sn = _signup_step_no(steps)
    if "실패" in result:
        return last <= sn          # 가입하기 단계에서 실패한 것도 가입 안 됨
    return last < sn               # 가입하기 누르기 전에 멈춤


def acc_set_valid(acc_id, v):
    """accounts.csv '유효' 칸 (N이면 시나리오2에서 뺌) — 칸이 없으면 맨 뒤에 만듦"""
    try:
        with _ACC_LOCK:
            head, body = acc_table_load()
            if "유효" not in head:
                head.append("유효")
                for r in body:
                    r.append("")
            ci = head.index("유효")
            for r in body:
                if r[1] == acc_id:
                    r[ci] = v
            acc_table_save(head, body)
    except Exception:
        pass


def acc_restore_unlisted(ids):
    """뺄계정.txt로 뺐던 계정이 이제 목록에 없으면 → 버린계정.csv에서 accounts.csv로 되돌림 (순번은 맨 뒤)"""
    bp = os.path.join(BASE_DIR, "버린계정.csv")
    if not os.path.exists(bp):
        return
    try:
        with _ACC_LOCK:
            with open(bp, encoding="utf-8-sig") as f:
                rows = [r for r in csv.reader(f) if r]
            if not rows:
                return
            bh, bb = rows[0], rows[1:]
            back = [r for r in bb if len(r) > 1 and r[-1] == "뺄계정.txt에 적음" and r[1].strip() not in ids]
            if not back:
                return
            head, body = acc_table_load()
            have = {r[1].strip() for r in body}
            ni = head.index("순번") if "순번" in head else None
            di = head.index("담당") if "담당" in head else None
            mx = max([_int_or(r[ni], 0) for r in body] + [0]) if ni is not None else 0
            for r in back:
                if r[1].strip() in have:
                    continue
                nr = (r[:7] + [""] * 7)[:7] + [""] * (len(head) - 7)
                if ni is not None:
                    mx += 1
                    nr[ni] = str(mx)
                if di is not None and len(r) > 7:
                    nr[di] = r[7]
                body.append(nr)
            acc_table_save(head, body)
            keep = [r for r in bb if r not in back]
            with open(bp, "w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f).writerows([bh] + keep)
        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + "♻ 뺄계정.txt에서 지워짐 → accounts.csv로 되돌림: "
                    + ", ".join(r[1] for r in back) + " (순번 맨 뒤)\n")
    except Exception:
        pass


def acc_drop_listed():
    """뺄계정.txt(깃으로 같이 받음)에 적힌 아이디 → accounts.csv에서 빼고 버린계정.csv로 옮김
    반환: 뺄 아이디 모음 (대기열에서도 건너뜀)"""
    ids = set()
    try:
        with open(os.path.join(BASE_DIR, "뺄계정.txt"), encoding="utf-8-sig") as f:
            for ln in f:
                ln = ln.split("#")[0].strip()
                if ln:
                    ids.add(ln.split()[0].split(",")[0])
    except Exception:
        pass
    acc_restore_unlisted(ids)
    if not ids or not os.path.exists(ACCOUNTS_CSV):
        return ids
    try:
        with _ACC_LOCK:
            head, body = acc_table_load()
            gone = [r for r in body if r[1].strip() in ids]
            if not gone:
                return ids
            keep = [r for r in body if r[1].strip() not in ids]
            acc_table_save(head, keep)
            bp = os.path.join(BASE_DIR, "버린계정.csv")
            new = not os.path.exists(bp)
            with open(bp, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(head[:7] + ["원래PC", "버린이유"])
                di = head.index("담당") if "담당" in head else None
                for r in gone:
                    w.writerow(r[:7] + [r[di] if di is not None else "", "뺄계정.txt에 적음"])
        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + "🗑 뺄계정.txt → accounts.csv에서 뺌: "
                    + ", ".join(r[1] for r in gone) + " (버린계정.csv로 옮김)\n")
    except Exception:
        pass
    return ids


LAST_NO_TXT = None   # BASE_DIR 정해진 뒤 채움


def _last_no_path():
    return os.path.join(BASE_DIR, "마지막순번.txt")


def last_no_load():
    """마지막으로 한 순번 (없으면 0) — 오늘(05시 기준)이 아니면 0 (새 날은 1번부터)"""
    try:
        v = open(_last_no_path(), encoding="utf-8").read().split()
        if len(v) > 2 and float(v[2]) != game_day_start():
            return 0, ""
        return int(v[0]), (v[1] if len(v) > 1 else "")
    except Exception:
        return 0, ""


def last_no_day():
    try:
        v = open(_last_no_path(), encoding="utf-8").read().split()
        return float(v[2]) if len(v) > 2 else None
    except Exception:
        return None


def last_no_save(no, acc_id):
    try:
        with open(_last_no_path(), "w", encoding="utf-8") as f:
            f.write(f"{no} {acc_id} {int(game_day_start())}")
    except Exception:
        pass


def acc_renumber_by_access():
    """순번 다시 매기기: 가장 오래 접속 안 한 캐릭터가 1번 (캐릭터 없는 계정은 맨 뒤) — 담당은 그대로"""
    try:
        with _ACC_LOCK:
            head, body = acc_table_load()
            if "순번" not in head or not body:
                return False
            ni = head.index("순번")
            order = sorted(range(len(body)), key=lambda i: (
                0 if body[i][5].strip() else 1,            # 레벨 기록 없는 계정(캐릭터 없음)은 맨 뒤
                0 if _parse_ts(body[i][6]) > 0 else 1, _parse_ts(body[i][6]), _parse_ts(body[i][0]), i))
            for n, i in enumerate(order, 1):
                body[i][ni] = str(n)
            body = [body[i] for i in order]
            acc_table_save(head, body)
        try:
            with open(_last_no_path(), "w", encoding="utf-8") as f:
                f.write(f"0 - {int(game_day_start())}")
        except Exception:
            pass
        return True
    except Exception:
        return False


def _int_or(v, d):
    try:
        return int(str(v).strip())
    except Exception:
        return d


def acc_assign_no(acc_id, owner=""):
    """새로 만든 계정에 순번(맨 뒤 번호) / 담당 붙이기 — 칸이 있을 때만"""
    try:
        with _ACC_LOCK:
            head, body = acc_table_load()
            if "순번" not in head:
                return
            ni = head.index("순번")
            di = head.index("담당") if "담당" in head else None
            mx = max([_int_or(r[ni], 0) for r in body] + [0])
            ch = False
            for r in body:
                if r[1] == acc_id:
                    if not r[ni].strip():
                        r[ni] = str(mx + 1)
                        ch = True
                    if di is not None and owner and not r[di].strip():
                        r[di] = owner
                        ch = True
            if ch:
                acc_table_save(head, body)
    except Exception:
        pass


def acc_set_result(acc_id, text):
    try:
        with _ACC_LOCK:
            head, body = acc_table_load()
            for r in body:
                if r[1] == acc_id:
                    r[4] = text
            acc_table_save(head, body)
    except Exception:
        pass


def game_day_start():
    """게임 하루 시작 = 오전 5시 (지금이 새벽 5시 전이면 어제 5시)"""
    now = time.localtime()
    t = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 5, 0, 0, 0, 0, -1))
    if time.time() < t:
        t -= 86400
    return t


def _parse_ts(v):
    # 엑셀로 열었다 저장하면 초가 빠지거나 '/'로 바뀜 → 여러 모양 다 읽기
    for fm in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M"):
        try:
            return time.mktime(time.strptime((v or "").strip(), fm))
        except Exception:
            pass
    return 0.0


def acc_done_today(acc_id):
    """오늘(05시 이후) 이미 만들었거나 접속했거나, 오늘 출석 Y면 True"""
    try:
        head, body = acc_table_load()
        b = game_day_start()
        col = _today_col()
        ci = head.index(col) if col in head else None
        for r in body:
            if r[1] == acc_id:
                if _parse_ts(r[0]) >= b or _parse_ts(r[6]) >= b:
                    return True
                if ci is not None and r[ci] == "Y":
                    return True
        return False
    except Exception:
        return False


def acc_table_save(head, body):
    tmp = ACCOUNTS_CSV + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(head)
        w.writerows(body)
    os.replace(tmp, ACCOUNTS_CSV)


def acc_ensure_today():
    """오늘 날짜 칸(예: 12/17)이 없으면 만들고 모든 계정을 N으로"""
    with _ACC_LOCK:
        try:
            head, body = acc_table_load()
            col = _today_col()
            try:
                with open(ACCOUNTS_CSV, encoding="utf-8-sig") as f:
                    old_head = next(csv.reader(f), [])
            except Exception:
                old_head = []
            if col not in head:
                head.append(col)
                for r in body:
                    r.append("N")
            if head != old_head and (body or os.path.exists(ACCOUNTS_CSV)):
                acc_table_save(head, body)       # 새 칸(레벨·마지막접속·오늘 날짜)이 생겼으면 저장
            return True
        except Exception:
            return False


def _blue_text_mask(bgr):
    """하늘색 글자(캐릭터 이름) 부분만 흰색인 흑백 그림"""
    h = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    m = (h[..., 0] >= 90) & (h[..., 0] <= 115) & (h[..., 1] >= 30) & (h[..., 1] <= 170) & (h[..., 2] >= 170)
    return (m * 255).astype(np.uint8)


def acc_update(acc_id, level=None, attend=None, touched=False, name=None):
    """그 계정 줄의 레벨 / 오늘 출석(Y) 바꾸기"""
    with _ACC_LOCK:
        try:
            head, body = acc_table_load()
            col = _today_col()
            if col not in head:
                head.append(col)
                for r in body:
                    r.append("N")
            ci = head.index(col)
            changed = False
            for r in body:
                if r[1] == acc_id:
                    if level is not None:
                        r[5] = str(level)
                    if attend is not None:
                        r[ci] = "Y" if attend else "N"
                    if touched:
                        r[6] = time.strftime("%Y-%m-%d %H:%M:%S")
                    if name:
                        r[3] = name
                    changed = True
            if changed:
                acc_table_save(head, body)
            return changed
        except Exception:
            return False


def acc_attended_today(acc_id):
    try:
        head, body = acc_table_load()
        col = _today_col()
        if col not in head:
            return False
        ci = head.index(col)
        return any(r[1] == acc_id and r[ci] == "Y" for r in body)
    except Exception:
        return False


def _used_ids():
    try:
        with open(ACCOUNTS_CSV, encoding="utf-8-sig") as f:
            return {r[1].strip() for r in csv.reader(f) if len(r) > 1}
    except Exception:
        return set()


def gen_id(prefix, length):
    pool = string.ascii_lowercase + string.digits
    body_len = length - len(prefix)
    used = _used_ids()
    for _ in range(50):
        first = "" if prefix else random.choice(string.ascii_lowercase)
        rest = "".join(random.choice(pool) for _ in range(body_len - len(first)))
        if rest and not any(c.isdigit() for c in rest):
            rest = rest[:-1] + random.choice(string.digits)     # 숫자 1개 이상 → 남과 겹칠 확률 줄임
        cand = prefix + first + rest
        if cand not in used:
            return cand
    return cand


def gen_pw(length):
    # 대문자·소문자·숫자 최소 1개씩 포함 (복잡도 규칙 대비)
    must = [random.choice(string.ascii_uppercase), random.choice(string.ascii_lowercase),
            random.choice(string.digits)]
    pool = string.ascii_letters + string.digits
    chars = must + [random.choice(pool) for _ in range(length - 3)]
    random.shuffle(chars)
    return "".join(chars)


def gen_name_en(length):
    s = "".join(random.choice(string.ascii_lowercase) for _ in range(length))
    return s.capitalize()


# 캐릭터명: 있을 법한 한국어 단어 (롤 챔피언·만화 캐릭터 한글 이름·상호·물건·자연 등)
KR_WORDS = """
아리 티모 야스오 가렌 럭스 징크스 베인 아칼리 리븐 제드 카타리나 이즈리얼 애쉬 케이틀린 다리우스
갈리오 그레이브즈 나미 소나 쓰레쉬 블리츠 말파이트 람머스 아무무 애니 진 세나 루시안 요네 사일러스
세트 비에고 그웬 아펠리오스 카이사 자야 라칸 바드 탈리야 오른 녹턴 워윅 우디르 피오라 카밀
나루토 사스케 카카시 이타치 루피 조로 상디 우솝 쵸파 나미 로빈 고쿠 베지터 오공 크리링 피콜로
코난 짱구 도라에몽 진구 퉁퉁이 이누야샤 탄지로 젠이츠 이노스케 렌고쿠 카구라 긴토키 강백호 서태웅
채치수 정대만 송태섭 둘리 고길동 또치 희동이 하니 홍길동 일지매 임꺽정 전우치 손오공 저팔계 사오정
백두산 한라산 지리산 설악산 금강산 독도 제주 부산 강릉 여수 경주 전주 춘천 목포 통영 안동
컴퓨터 기계 카드 페브리즈 삼다수 새우깡 초코파이 빼빼로 꼬깔콘 박카스 비타민 바나나우유 맛동산 홈런볼
붕어빵 호떡 떡볶이 순대 김밥 라면 짜장면 짬뽕 탕수육 치킨 피자 햄버거 냉면 비빔밥 불고기 갈비
호랑이 다람쥐 고양이 강아지 너구리 여우 늑대 곰돌이 토끼 거북이 펭귄 독수리 까치 참새 고래 상어
번개 천둥 바람 구름 하늘 바다 은하수 별빛 달빛 햇살 무지개 소나기 눈꽃 단풍 벚꽃 해바라기
냉장고 세탁기 선풍기 자전거 오토바이 기차 버스 택시 비행기 우산 연필 지우개 공책 가방 시계 안경
장군 대장 선장 기사 마법사 도사 무사 검객 궁수 사냥꾼 대장장이 농부 어부 요리사 의사 박사
감자 고구마 옥수수 당근 수박 참외 딸기 포도 사과 귤 복숭아 자두 앵두 호박 오이 마늘
""".split()


def gen_name(length=6):
    """한국어 캐릭터명 (2~6글자): 단어 하나 또는 두 단어 붙이기"""
    for _ in range(30):
        a = random.choice(KR_WORDS)
        if random.random() < 0.6:
            b = random.choice(KR_WORDS)
            if b != a and 2 <= len(a) + len(b) <= 6:
                return a + b
        if 2 <= len(a) <= 6 and random.random() < 0.3:
            return a
    return random.choice([w for w in KR_WORDS if 2 <= len(w) <= 6])


def gen_id_kr():
    """아이디: ajrwn + 숫자 3자리 + 영어 1자리 (겹치지 않게)"""
    used = _used_ids()
    for _ in range(200):
        cand = "ajrwn" + "".join(random.choice(string.digits) for _ in range(3)) + random.choice(string.ascii_lowercase)
        if cand not in used:
            return cand
    return cand


# ---------- 이미지 (한글 경로 지원) ----------
# 노트북용: 게임 UI가 1.25배 크게 나와서 그림·좌표를 따로 씀 (images_노트북 폴더 + _좌표.json)
LAPTOP = False
IMG_DIR_LAP = os.path.join(BASE_DIR, "images_노트북")
LAP_K = 1.25


def set_laptop(on):
    global LAPTOP
    if bool(on) != LAPTOP:
        LAPTOP = bool(on)
        _CTPL.clear()


def lap_info():
    """노트북 그림별 위치 정보 {그림: {"pc": [x,y], "lap": [x,y], "k": 배율}} + 고정 좌표"""
    global _LAPINFO
    try:
        return _LAPINFO
    except NameError:
        pass
    try:
        with open(os.path.join(IMG_DIR_LAP, "_좌표.json"), encoding="utf-8") as f:
            _LAPINFO = json.load(f)
    except Exception:
        _LAPINFO = {}
    return _LAPINFO


def img_path(name):
    if LAPTOP and name:
        q = os.path.join(IMG_DIR_LAP, name)
        if os.path.isfile(q):
            return q
    p = os.path.join(IMG_DIR, name)
    if name and not os.path.isfile(p):
        # 압축을 풀다 images\images 처럼 한 겹 더 들어간 경우도 찾기
        for sub in ("images", os.path.join("images", "images")):
            q = os.path.join(IMG_DIR, sub, name)
            if os.path.isfile(q):
                return q
    return p


def img_exists(name):
    """이름이 비어 있으면 '없음' (폴더 자체를 있다고 착각하지 않도록)"""
    return bool(name) and os.path.isfile(img_path(name))


def imread_gray(path):
    if not os.path.isfile(path):
        return None
    return cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)


_CTPL = {}


def foreground_rect():
    """지금 앞에 떠 있는 창의 위치 (윈도우만) → (left, top, right, bottom) 또는 None"""
    if sys.platform != "win32":
        return None
    try:
        import ctypes.wintypes as wt
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        rc = wt.RECT()
        if hwnd and ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rc)):
            return rc.left, rc.top, rc.right, rc.bottom
    except Exception:
        pass
    return None


# 노트북용: 게임 메뉴판 같은 일부 화면이 1.25배 크게 나옴 → 기본 크기로 못 찾으면 이 배율로 한 번 더
EXTRA_SCALES = []
# 1.25배로 다시 찾는 건 '메뉴판·출석·우편' 그림만 (다른 그림까지 하면 엉뚱한 곳을 누름)
EXTRA_SCALE_IMAGES = {"마_출석체크.png", "마_우편함.png", "마_우편함2.png", "규_메뉴창.png", "마_출석보상창.png",
                      "마_모두받기.png", "마_모두받기2.png", "마_우편창.png", "s2_getall.png", "s2_mail.png"}


def load_color_tpl(name):
    """색 비교용 컬러 그림 (한 번만 읽음)"""
    if name not in _CTPL:
        path = img_path(name)
        _CTPL[name] = (cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
                       if os.path.isfile(path) else None)
    return _CTPL[name]


def imwrite(path, image):
    ok, buf = cv2.imencode(".png", image)
    if ok:
        buf.tofile(path)


def find_in_rect(tpl, threshold, rect):
    l, t, r, b = rect
    with mss.mss() as s:
        mon = s.monitors[0]
        l, t = max(l, mon["left"]), max(t, mon["top"])
        r, b = min(r, mon["left"] + mon["width"]), min(b, mon["top"] + mon["height"])
        if r - l < tpl.shape[1] or b - t < tpl.shape[0]:
            return None, None, 0.0
        shot = np.array(s.grab({"left": l, "top": t, "width": r - l, "height": b - t}))
    g = cv2.cvtColor(shot, cv2.COLOR_BGRA2GRAY)
    res = cv2.matchTemplate(g, tpl, cv2.TM_CCOEFF_NORMED)
    _, maxv, _, loc = cv2.minMaxLoc(res)
    if maxv >= threshold:
        h, w = tpl.shape[:2]
        return l + loc[0] + w // 2, t + loc[1] + h // 2, maxv
    return None, None, maxv


def find_best_for_window(tpl, threshold, rect, pt, strict=False):
    """화면 전체에서 맞는 곳을 모두 찾고: 그 창 범위 안 → 없으면 pt(앞에서 누른 곳)에 가장 가까운 것"""
    with mss.mss() as s:
        mon = s.monitors[0]
        shot = np.array(s.grab(mon))
    g = cv2.cvtColor(shot, cv2.COLOR_BGRA2GRAY)
    if tpl.shape[0] > g.shape[0] or tpl.shape[1] > g.shape[1]:
        return None, None, 0.0
    res = cv2.matchTemplate(g, tpl, cv2.TM_CCOEFF_NORMED)
    h, w = tpl.shape[:2]
    best = float(res.max())
    cands = []
    for _ in range(12):
        _, mv, _, loc = cv2.minMaxLoc(res)
        if mv < threshold:
            break
        cands.append((mon["left"] + loc[0] + w // 2, mon["top"] + loc[1] + h // 2, mv))
        res[max(0, loc[1] - h):loc[1] + h, max(0, loc[0] - w):loc[0] + w] = -1
    if not cands:
        return None, None, best
    if rect:
        inside = [c for c in cands if rect[0] <= c[0] <= rect[2] and rect[1] <= c[1] <= rect[3]]
        if inside:
            return inside[0]
        if strict:
            return None, None, best        # 새 창 안에 없으면 다른 창 것은 절대 안 누름
    if pt is None:
        return cands[0]
    c = min(cands, key=lambda c: (c[0] - pt[0]) ** 2 + (c[1] - pt[1]) ** 2)
    return c


# ===================== 강화 매크로 (본케 '악몽' 창): 상자 열기 → 화룡의 수정 다중 강화 0→+5 → 반복 =====================
ENH_REF_H = 781          # 강_*.png 를 딴 게임 화면 세로 (창 크기가 달라도 이 비율로 맞춤)
_ENH_TPL = {}


def enh_tpl(name):
    """강_*.png (회색) — 사용자가 지정한 상자(강화상자.png, 이 PC에만 있음)가 있으면 그걸 씀"""
    if name not in _ENH_TPL:
        p = os.path.join(BASE_DIR, "강화상자.png") if name == "강_상자.png" else ""
        if not (p and os.path.exists(p)):
            p = os.path.join(IMG_DIR, name)
        _ENH_TPL[name] = cv2.imdecode(np.fromfile(p, np.uint8), cv2.IMREAD_GRAYSCALE)
    return _ENH_TPL[name]


def enh_match(gray, name, k, area=None, many=False, thr=0.8):
    """gray(게임 화면 회색) 에서 그림 찾기. area=(x0,y0,x1,y1) gray 안 좌표.
    → (x, y, 점수) 가운데 좌표 / many=True 면 thr 넘는 것 전부"""
    t = enh_tpl(name)
    t = cv2.resize(t, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
    ox = oy = 0
    if area:
        x0, y0 = max(0, int(area[0])), max(0, int(area[1]))
        x1, y1 = min(gray.shape[1], int(area[2])), min(gray.shape[0], int(area[3]))
        gray, ox, oy = gray[y0:y1, x0:x1], x0, y0
    th, tw = t.shape[:2]
    if gray.shape[0] < th or gray.shape[1] < tw:
        return [] if many else (None, None, 0.0)
    res = cv2.matchTemplate(gray, t, cv2.TM_CCOEFF_NORMED)
    if not many:
        _, v, _, p = cv2.minMaxLoc(res)
        return ox + p[0] + tw // 2, oy + p[1] + th // 2, float(v)
    out = []
    for _ in range(400):
        _, v, _, p = cv2.minMaxLoc(res)
        if v < thr:
            break
        out.append((ox + p[0] + tw // 2, oy + p[1] + th // 2, float(v)))
        res[max(0, p[1] - th // 2):p[1] + th // 2 + 1, max(0, p[0] - tw // 2):p[0] + tw // 2 + 1] = -1
    return out


def enh_read_count(bgr, k):
    """소지품 '129/300' 부분(bgr) → 129 (못 읽으면 None). 숫자 모양은 강_숫자.png (0~9, 4는 없음 → 안 맞는 글자 = 4)"""
    try:
        g = bgr.max(axis=2).astype(np.float32)
        m = (g > 140).astype(np.uint8)
        _n, _l, st, _c = cv2.connectedComponentsWithStats(m)
        cs = [s for s in st[1:] if s[3] >= 8 and s[4] >= 6]
        if not cs:
            return None
        hm = max(s[3] for s in cs)
        sls = [s for s in cs if s[3] >= hm - max(1, round(hm * 0.06))]       # '/' 는 숫자보다 키가 큼
        if not sls:
            return None
        sl0 = max(sls, key=lambda s: s[1])                 # 맨 아래 줄의 '/' (위쪽 아이템 개수 숫자는 빼려고)
        scy = sl0[1] + sl0[3] / 2.0
        cs = sorted([s for s in cs if s[3] >= hm * 0.6 and abs(s[1] + s[3] / 2.0 - scy) < sl0[3] * 0.4],
                    key=lambda s: s[0])
        sl = [i for i, s in enumerate(cs) if s[0] == sl0[0] and s[1] == sl0[1]]
        if not sl or sl[0] == 0:
            return None
        wd = sorted(s[2] for s in cs if s[3] < hm * 0.95)
        wmed = wd[len(wd) // 2] if wd else 8
        strip = enh_tpl("강_숫자.png").astype(np.float32)
        bank = []
        for d in range(10):
            gl = strip[1:17, d * 10 + 1:d * 10 + 9]
            if gl.max() > 50:
                gl = gl - gl.mean()
                bank.append((d, gl / (np.linalg.norm(gl) + 1e-6)))
        out = ""
        for s in cs[:sl[0]]:
            if s[2] <= wmed * 0.66:
                out += "1"
                continue
            gl = cv2.resize(g[s[1]:s[1] + s[3], s[0]:s[0] + s[2]], (8, 16), interpolation=cv2.INTER_AREA)
            gl = gl - gl.mean()
            gl = gl / (np.linalg.norm(gl) + 1e-6)
            d, v = max(((d, float((b * gl).sum())) for d, b in bank), key=lambda x: x[1])
            out += str(d) if v >= 0.6 else "4"
        n = int(out)
        return n if 0 <= n <= 300 else None
    except Exception:
        return None


def enh_read_number(bgr):
    """다중 강화 창 주문서 개수 '6,050' 부분(bgr, 기준 화면 크기) → 6050 (못 읽으면 None). 숫자 모양은 강_숫자.png 와 같은 글꼴"""
    try:
        g = bgr.max(axis=2).astype(np.float32)
        _n, _l, st, _c = cv2.connectedComponentsWithStats((g > 150).astype(np.uint8))
        cs = sorted([s for s in st[1:] if 12 <= s[3] <= 20 and s[2] >= 2], key=lambda s: s[0])
        if not cs:
            return None
        strip = enh_tpl("강_숫자.png").astype(np.float32)
        bank = []
        for d in range(10):
            gl = strip[1:17, d * 10 + 1:d * 10 + 9]
            if gl.max() > 50:
                gl = gl - gl.mean()
                bank.append((d, gl / (np.linalg.norm(gl) + 1e-6)))
        out = ""
        for s in cs:
            if s[2] <= 4:
                out += "1"
                continue
            gl = cv2.resize(g[s[1]:s[1] + s[3], s[0]:s[0] + s[2]], (8, 16), interpolation=cv2.INTER_AREA)
            gl = gl - gl.mean()
            gl = gl / (np.linalg.norm(gl) + 1e-6)
            d, v = max(((d, float((b * gl).sum())) for d, b in bank), key=lambda x: x[1])
            out += str(d) if v >= 0.55 else "4"
        return int(out) if out else None
    except Exception:
        return None


def find_near(tpl, threshold, cx, cy, radius):
    """녹화 위치(cx, cy = 이미지 중심 예상 위치) 주변 ±radius 안에서만 찾기.
    (x, y, 점수) — 못 찾으면 x, y = None"""
    h, w = tpl.shape[:2]
    with mss.mss() as s:
        v = s.monitors[0]
        left = max(v["left"], int(cx - w // 2 - radius))
        top = max(v["top"], int(cy - h // 2 - radius))
        right = min(v["left"] + v["width"], int(cx + w - w // 2 + radius))
        bottom = min(v["top"] + v["height"], int(cy + h - h // 2 + radius))
        if right - left < w or bottom - top < h:
            return None, None, 0.0
        shot = np.array(s.grab({"left": left, "top": top, "width": right - left, "height": bottom - top}))
    area = cv2.cvtColor(shot, cv2.COLOR_BGRA2GRAY)
    res = cv2.matchTemplate(area, tpl, cv2.TM_CCOEFF_NORMED)
    _, maxv, _, loc = cv2.minMaxLoc(res)
    if maxv >= threshold:
        return left + loc[0] + w // 2, top + loc[1] + h // 2, maxv
    return None, None, maxv


def find_on_screen(tpl, threshold):
    with mss.mss() as s:
        mon = s.monitors[0]
        shot = np.array(s.grab(mon))
    screen = cv2.cvtColor(shot, cv2.COLOR_BGRA2GRAY)
    if tpl.shape[0] > screen.shape[0] or tpl.shape[1] > screen.shape[1]:
        return None, None, 0.0
    res = cv2.matchTemplate(screen, tpl, cv2.TM_CCOEFF_NORMED)
    _, maxv, _, loc = cv2.minMaxLoc(res)
    if maxv >= threshold:
        h, w = tpl.shape[:2]
        return mon["left"] + loc[0] + w // 2, mon["top"] + loc[1] + h // 2, maxv
    return None, None, maxv


def parse_key_combo(text):
    alias = {"ctrl": "ctrl_l", "control": "ctrl_l", "alt": "alt_l", "shift": "shift_l",
             "win": "cmd", "del": "delete", "pgup": "page_up", "pgdn": "page_down"}
    keys = []
    for part in text.lower().replace(" ", "").split("+"):
        if not part:
            continue
        name = alias.get(part, part)
        if hasattr(keyboard.Key, name):
            keys.append(getattr(keyboard.Key, name))
        elif len(part) == 1:
            keys.append(keyboard.KeyCode.from_char(part))
        else:
            raise ValueError(f"알 수 없는 키: {part}")
    return keys


def smart_needs_rec(step):
    """규칙(항상 규칙)이 있으면 녹화 없어도 됨"""
    return step["type"] == "smart" and not step.get("items") and \
        not (step.get("always") or {}).get("rules") and not (step.get("assist") or {}).get("rules")


def _row_index(iid):
    """목록 줄 이름 → 단계 번호 (퀘스트 순서 줄 's3_2'는 그 단계 3)"""
    iid = str(iid)
    if iid.startswith("s"):
        return int(iid[1:].split("_")[0])
    return int(iid)


def step_sub_lines(step):
    """스마트 단계 밑에 보여줄 순서 목록: [(보여줄 글, 진행도 이름)]"""
    out = []
    if step.get("type") != "smart":
        return out
    stages = [sg for sg in (step.get("stages") or []) if sg.get("markers")]
    for n, sg in enumerate(stages, 1):
        out.append((f"{n}. {sg['name']}", sg["name"]))
    if step.get("stage_default"):
        out.append((f"·  {step['stage_default']['name']} (안내 따라가기)", step["stage_default"]["name"]))
    for n, t in enumerate(step.get("show_list") or [], 1):
        out.append((f"{n}. {t}", t))
    return out


def describe(step):
    t = step["type"]
    memo = step.get("memo", "")
    if t in IMAGE_STEPS:
        mark = "" if img_exists((step.get("image", ""))) else "⚠ 이미지 없음 · "
        pin = ""
        if step.get("pos") and step.get("radius", 120) > 0:
            pin = f"📍({step['pos'][0]},{step['pos'][1]}) ±{step.get('radius', 120)} "
        return f"{mark}{pin}{memo or step.get('image', '')}  ({step.get('timeout', 20)}초)"
    if smart_needs_rec(step):
        return f"⚠ 녹화 필요 — 이 단계를 선택하고 F7 · {memo}"
    if t == "smart" and not step.get("items"):
        n = len((step.get("always") or {}).get("rules", []))
        return f"규칙 {n}개로 진행 (녹화 필요 없음) · {memo}"
    if t == "smart":
        its = step.get("items", [])
        nc = sum(1 for it in its if it["type"] in IMAGE_STEPS)
        miss = sum(1 for it in its if it["type"] in IMAGE_STEPS and not img_exists(it.get("image", "")))
        amiss = sum(len(rule_missing(r)) for rs in smart_rule_sets(step) for r in rs)
        mark = (f"⚠ 이미지 {miss}개 없음 · " if miss else "") + (f"⚠ 규칙 {amiss}개 지정 필요 · " if amiss else "")
        return f"{mark}{memo} — 동작 {len(its)}개 (그림 클릭 {nc}) · 앞 {step.get('window', 6)}개까지 보며 따라감"
    if t == "watch":
        rules = step.get("rules", [])
        miss = sum(len(rule_missing(r)) for r in rules) + (
            1 if step.get("end_image") and not img_exists(step["end_image"]) else 0)
        mark = f"⚠ 지정 안 된 것 {miss}개 · " if miss else ""
        end = "끝 표시 있음" if step.get("end_image") else f"최대 {step.get('max_minutes', 30)}분"
        return f"{mark}{memo} — 규칙 {len(rules)}개 · {end} · {step.get('idle_seconds', 90)}초 멈추면 중단"
    if t == "check_error":
        miss = [d.split(" (")[0] for k, d, req in ERROR_SLOTS
                if req and not img_exists((step.get(k, "")))]
        mark = f"⚠ 이미지 없음: {', '.join(miss)} · " if miss else ""
        return f"{mark}{memo}  (실패 시 '{step.get('goto_image', '')}' 단계로, 최대 {step.get('max_retries', 10)}회)"
    detail = {"type_text": step.get("text", ""), "key": step.get("key", ""),
              "clear": f"Ctrl+A·Del + 백스페이스 {step.get('count', 30)}회",
              "click_pos": ("⚠ 좌표 없음 — 마우스 올리고 F4" if pos_missing(step) else
                            f"화면 좌표 ({step.get('x')}, {step.get('y')})")
                           + (" 더블클릭" if step.get("clicks", 1) == 2 else ""),
              "sleep": f"{step.get('seconds', 1)}초"}.get(t, "")
    return " · ".join(x for x in (memo, detail) if x)


class ImageMacroApp:
    def __init__(self, root):
        self.root = root
        self.steps = []
        self.running = False
        self.stop_flag = threading.Event()
        self.ui_q = queue.Queue()
        self.kb = keyboard.Controller()
        self.ms = mouse.Controller()
        self.last_acc = None   # 마지막으로 쓴 계정 (이어서 실행용)
        # 따라하기 녹화
        self.collecting = False      # 📸 장면 모으기 모드 (F6 = 화면 저장)
        self.scene_region = self._load_region()   # (left, top, width, height) — 게임 화면 영역
        self.teaching = False
        self.teach_q = queue.Queue()
        self.teach_insert = 0
        self.teach_added = 0
        self.win_rect = (0, 0, 0, 0)
        self._tl = threading.local()

        self._build_ui()
        self.listener = keyboard.Listener(on_press=self._on_key)
        self.listener.daemon = True
        self.listener.start()
        self.m_listener = mouse.Listener(on_click=self._on_teach_click)
        self.m_listener.daemon = True
        self.m_listener.start()
        threading.Thread(target=self._teach_worker, daemon=True).start()
        self.root.after(50, self._poll_ui)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ================= 화면 =================
    def _build_ui(self):
        r = self.root
        r.title(f"매클 ver.{APP_VERSION} (튜토리얼 규칙 확인 중...)")
        r.attributes("-topmost", False)      # 게임 화면을 가리지 않게 (항상 위 X)
        pad = {"padx": 5, "pady": 3}

        self.status = tk.StringVar(value="대기 중 — [기본 시나리오 만들기]부터 시작하세요")
        self.status_lbl = tk.Label(r, textvariable=self.status, font=("맑은 고딕", 11, "bold"),
                                   bg="#dfe6e9", pady=6)
        self.status_lbl.grid(row=0, column=0, columnspan=2, sticky="ew", **pad)

        lf = ttk.Frame(r)
        lf.grid(row=1, column=0, sticky="nsew", **pad)
        self._list_frame = lf
        self.tree = ttk.Treeview(lf, columns=("no", "type", "desc"), show="headings", height=18)
        for col, txt, w in (("no", "#", 35), ("type", "종류", 95), ("desc", "내용", 360)):
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=w, anchor="center" if col == "no" else "w")
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.configure(selectmode="extended")   # Ctrl/Shift+클릭으로 여러 개 선택
        self.tree.bind("<Double-1>", lambda e: self.edit_step())
        self.tree.bind("<Prior>", lambda e: (self.move_step(-1), "break")[1])    # Page Up
        self.tree.bind("<Next>", lambda e: (self.move_step(1), "break")[1])      # Page Down
        self.tree.bind("<Delete>", lambda e: (self.delete_step(), "break")[1])
        self.tree.tag_configure("current", background="#ffeaa7")
        self.tree.tag_configure("group", background="#dfe6e9", font=("맑은 고딕", 9, "bold"))
        self.tree.tag_configure("sub", foreground="#2d3436")
        self.tree.tag_configure("stage_now", background="#55efc4", font=("맑은 고딕", 9, "bold"))
        self.tree.tag_configure("missing", foreground="#d63031")

        bf = ttk.Frame(r)
        bf.grid(row=1, column=1, sticky="n", **pad)
        self.edit_frames = [bf]
        buttons = [
            ("📐 게임 화면 영역 지정", self.select_scene_region),
            ("📸 장면 모으기 (켜면 F6=화면 저장)", self.toggle_collect),
            ("📂 장면캡처 폴더 열기", self.open_scene_dir),
            ("★ 기본 시나리오 만들기", self.make_default),
            ("🔁 가입/로그인창 → 좌표 방식", self.convert_protected),
            ("🎥 따라하기 녹화 (F7)", self.toggle_teach),
            ("🧠 선택 단계 → 스마트 재생", self.wrap_selected_smart),
            ("📷 선택 단계 이미지 지정 (F6=즉시)", self.recapture_selected),
            None,
            ("📷 + 이미지 클릭", lambda: self.capture_new("click")),
            ("📷 + 있으면 클릭(팝업)", lambda: self.capture_new("click_if")),
            ("📷 + 나올때까지 대기", lambda: self.capture_new("wait_img")),
            ("+ 아이디 입력", lambda: self.add_step({"type": "type_id"})),
            ("+ 비밀번호 입력", lambda: self.add_step({"type": "type_pw"})),
            ("+ 캐릭터명 입력", lambda: self.add_step({"type": "type_name"})),
            ("+ 규칙 반복 (퀘스트)", self.add_watch),
            ("+ 좌표 클릭 (F4 핫키 꺼짐)", lambda: messagebox.showinfo(
                "좌표 클릭", "F4 핫키는 꺼져 있습니다. 좌표는 단계를 더블클릭해서 X·Y를 직접 고치세요.\n\n"
                             "· 좌표 클릭 단계를 선택한 상태면 → 그 단계의 위치가 바뀜\n"
                             "· 다른 단계를 선택한 상태면 → 그 아래에 새 단계 추가\n\n"
                             "캡처가 막힌 창(회원가입/로그인 등)에 쓰세요.")),
            ("+ 칸 비우기", lambda: self.add_step(dict(CLEAR))),
            ("+ 글자 입력", self.add_text_step),
            ("+ 키 누르기", self.add_key_step),
            ("+ 대기(초)", self.add_sleep_step),
            None,
            ("▲ 위로 (PgUp)", lambda: self.move_step(-1)),
            ("▼ 아래로 (PgDn)", lambda: self.move_step(1)),
            ("수정 (더블클릭)", self.edit_step),
            ("삭제 (Del)", self.delete_step),
            ("🔍 찾기 테스트", self.test_find),
        ]
        for b in buttons:
            if b is None:
                ttk.Separator(bf).pack(fill="x", pady=4)
            else:
                ttk.Button(bf, text=b[0], command=b[1]).pack(fill="x", pady=1)

        of = ttk.LabelFrame(r, text=" 실행 설정 ")
        of.grid(row=2, column=0, columnspan=2, sticky="ew", **pad)
        self.edit_frames.append(of)
        self.repeat = tk.IntVar(value=1)
        self.step_gap = tk.DoubleVar(value=0.4)
        self.loop_gap = tk.DoubleVar(value=2.0)
        self.id_prefix = tk.StringVar(value="")
        self.id_len = tk.IntVar(value=8)
        self.pw_len = tk.IntVar(value=8)
        self.name_len = tk.IntVar(value=8)
        self.type_mode = tk.StringVar(value="일반")
        self.cap_delay = tk.IntVar(value=0)
        self.keep_going = tk.BooleanVar(value=True)
        rows = [
            ("반복 횟수 (0=무한)", ttk.Spinbox(of, from_=0, to=99999, textvariable=self.repeat, width=7)),
            ("단계 사이 간격(초)", ttk.Spinbox(of, from_=0, to=10, increment=0.1, textvariable=self.step_gap, width=7)),
            ("반복 사이 대기(초)", ttk.Spinbox(of, from_=0, to=600, increment=0.5, textvariable=self.loop_gap, width=7)),
            ("아이디 앞글자(선택)", ttk.Entry(of, textvariable=self.id_prefix, width=9)),
            ("아이디 길이 3~8", ttk.Spinbox(of, from_=3, to=8, textvariable=self.id_len, width=7)),
            ("비밀번호 길이 8~32", ttk.Spinbox(of, from_=8, to=32, textvariable=self.pw_len, width=7)),
            ("캐릭터명 길이 2~8", ttk.Spinbox(of, from_=2, to=8, textvariable=self.name_len, width=7)),
            ("글자 입력 방식", ttk.Combobox(of, textvariable=self.type_mode, values=["일반", "게임용(키코드)"],
                                        state="readonly", width=13)),
            ("캡처 전 대기(초)", ttk.Spinbox(of, from_=0, to=10, textvariable=self.cap_delay, width=7)),
        ]
        for i, (label, w) in enumerate(rows):
            c = (i // 3) * 2
            ttk.Label(of, text=label).grid(row=i % 3, column=c, sticky="w", padx=4, pady=2)
            w.grid(row=i % 3, column=c + 1, sticky="w", padx=4, pady=2)
        ttk.Checkbutton(of, text="단계가 실패해도 멈추지 말고 다음 단계로", variable=self.keep_going).grid(
            row=4, column=0, columnspan=6, sticky="w", padx=4)
        self.current_acc = tk.StringVar(value="계정은 실행할 때 만들어지고 accounts.csv에 저장됩니다")
        ttk.Label(of, textvariable=self.current_acc, foreground="#0984e3").grid(
            row=3, column=0, columnspan=6, sticky="w", padx=4)

        sf = ttk.Frame(r)
        sf.grid(row=5, column=0, columnspan=2, sticky="ew", **pad)
        ttk.Label(sf, text="시나리오:", font=("맑은 고딕", 10, "bold")).pack(side="left", padx=2)
        self.scen_var = tk.StringVar(value=SCENARIOS[1][0])
        cb = ttk.Combobox(sf, textvariable=self.scen_var, values=[n for n, _ in SCENARIOS], state="readonly", width=26)
        cb.pack(side="left", padx=2)
        cb.bind("<<ComboboxSelected>>", lambda e: self.switch_scenario())
        # 데스크탑용(큰 모니터: 새 창은 항상 위쪽 가운데) / 노트북용(작은 화면: 다른 리니지M 창과 안 겹치는 자리)
        _pm = "데스크탑용"
        try:
            _v = open(os.path.join(BASE_DIR, "PC종류.txt"), encoding="utf-8").read().strip()
            if _v in ("데스크탑용", "노트북용"):
                _pm = _v
        except Exception:
            pass
        self.pc_mode = tk.StringVar(value=_pm)
        self._pc_mode = _pm
        pcb = ttk.Combobox(sf, textvariable=self.pc_mode, values=["데스크탑용", "노트북용"], state="readonly", width=9)
        pcb.pack(side="left", padx=2)

        def _pc_changed(_e=None):
            self._pc_mode = self.pc_mode.get()
            try:
                with open(os.path.join(BASE_DIR, "PC종류.txt"), "w", encoding="utf-8") as f:
                    f.write(self._pc_mode)
            except Exception:
                pass
            try:
                self.set_status(f"{self._pc_mode}로 바꿈 (새 게임 창 놓는 자리)", "#74b9ff")
            except Exception:
                pass
        pcb.bind("<<ComboboxSelected>>", _pc_changed)
        ttk.Button(sf, text="▶ 실행 (F10)", command=self.start).pack(side="left", padx=2)
        ttk.Button(sf, text="⏩ 선택 단계부터 (F9)", command=self.start_from_selected).pack(side="left", padx=2)
        ttk.Button(sf, text="■ 정지 (F8)", command=self.stop).pack(side="left", padx=2)
        sf2 = ttk.Frame(r)
        sf2.grid(row=6, column=0, columnspan=2, sticky="ew", padx=5, pady=1)
        ttk.Label(sf2, textvariable=self.current_acc, foreground="#0984e3", font=("맑은 고딕", 8)).pack(side="left")
        # 시나리오2: 순번 이어하기 (끊으면 다음 번호부터) / 원하는 번호부터 시작
        self.last_no_var = tk.StringVar(value="")
        ttk.Label(sf2, textvariable=self.last_no_var, foreground="#6c5ce7", font=("맑은 고딕", 9, "bold")).pack(side="right", padx=4)
        _ln = last_no_load()[0]
        self.start_no_var = tk.StringVar(value=str(_ln + 1 if _ln else 1))
        ttk.Button(sf2, text="💾 저장", width=6, command=self._save_start_no).pack(side="right", padx=(2, 0))
        _sp = ttk.Spinbox(sf2, from_=1, to=99999, width=6, textvariable=self.start_no_var)
        _sp.pack(side="right")
        _sp.bind("<Return>", lambda e: self._save_start_no())
        ttk.Label(sf2, text="시작 순번", font=("맑은 고딕", 9)).pack(side="right", padx=(8, 2))
        self.root.after(200, self._refresh_last_no)
        sf3 = ttk.Frame(r)
        sf3.grid(row=7, column=0, columnspan=2, sticky="ew", padx=5, pady=2)
        # 아래 버튼 두 줄 · 작은 글씨 (윗줄: 기록·캡처·설정 / 아랫줄: 본케·강화·부활)
        try:
            ttk.Style().configure("Small.TButton", font=("맑은 고딕", 8), padding=(2, 0))
            ttk.Style().configure("Small.TCheckbutton", font=("맑은 고딕", 8))
        except Exception:
            pass
        sf3a = ttk.Frame(sf3)
        sf3a.pack(side="top", fill="x")
        sf3b = ttk.Frame(sf3)
        sf3b.pack(side="top", fill="x", pady=(1, 0))
        ttk.Button(sf3a, style="Small.TButton", text="계정현황", command=self.show_acc_status).pack(side="left", padx=1)
        ttk.Button(sf3a, style="Small.TButton", text="시나리오2 기록", command=lambda: self._open_file("시나리오2_기록.csv")).pack(side="left", padx=1)
        ttk.Button(sf3a, style="Small.TButton", text="실행기록", command=lambda: self._open_file("실행기록.txt")).pack(side="left", padx=1)
        ttk.Button(sf3a, style="Small.TButton", text="막힘기록", command=lambda: self._open_file("막힘기록")).pack(side="left", padx=1)
        # 자동캡처 = 매크로가 누를 때마다 화면 저장 (문제 찾기용 · 판단에는 안 씀) → 기본 꺼짐
        try:
            self._auto_cap = open(os.path.join(BASE_DIR, "자동캡처설정.txt"), encoding="utf-8").read().strip() == "켜짐"
        except Exception:
            self._auto_cap = False
        self.autocap_btn = ttk.Button(sf3a, style="Small.TButton", command=self.toggle_auto_capture,
                                      text="🖼 자동캡처 켜짐" if self._auto_cap else "🖼 자동캡처 꺼짐")
        self.autocap_btn.pack(side="left", padx=2)
        self.cap_btn = ttk.Button(sf3a, style="Small.TButton", text="📸 클릭캡처 꺼짐", command=self.toggle_click_capture)
        self.cap_btn.pack(side="left", padx=2)
        ttk.Button(sf3a, style="Small.TButton", text="📂 캡처폴더", command=self.open_capture_dir).pack(side="left", padx=1)
        ttk.Button(sf3a, style="Small.TButton", text="🖥 화면세팅", command=self.layout_setup).pack(side="left", padx=1)
        ttk.Button(sf3a, style="Small.TButton", text="🏦 통장 계정", command=self._ask_recv_account).pack(side="left", padx=1)
        ttk.Button(sf3b, style="Small.TButton", text="🗡 본케 계정", command=self._ask_hunt_account).pack(side="left", padx=1)
        ttk.Button(sf3b, style="Small.TButton", text="🗡 본케 사냥", command=self.start_hunt).pack(side="left", padx=1)
        ttk.Button(sf3b, style="Small.TButton", text="🗼 탑 사냥", command=lambda: self.start_tower("탑")).pack(side="left", padx=1)
        ttk.Button(sf3b, style="Small.TButton", text="🏝 잊섬 사냥", command=lambda: self.start_tower("잊섬")).pack(side="left", padx=1)
        ttk.Button(sf3b, style="Small.TButton", text="👹 욕망의 동굴", command=lambda: self.start_tower("마족")).pack(side="left", padx=1)
        ttk.Button(sf3b, style="Small.TButton", text="⚔ 라스타 3캐릭", command=lambda: self.start_tower("라스타")).pack(side="left", padx=1)
        self.sub_btn = ttk.Button(sf3b, style="Small.TButton", text="⚔ 부케 " + ("켬" if self._sub_on() else "끔"), command=self._sub_toggle)
        self.sub_btn.pack(side="left", padx=1)
        ttk.Button(sf3b, style="Small.TButton", text="⚒ 강화 상자", command=self._ask_enh_box).pack(side="left", padx=1)
        ttk.Button(sf3b, style="Small.TButton", text="⚒ 강화", command=self.start_enhance).pack(side="left", padx=1)
        ttk.Button(sf3b, style="Small.TButton", text="💀 부활 복귀", command=self.start_revive).pack(side="left", padx=1)
        ttk.Button(sf3b, style="Small.TButton", text="🧪 복구 시험", command=self._recover_test).pack(side="left", padx=1)
        try:
            self._chain_on = open(os.path.join(BASE_DIR, "자동연결.txt"), encoding="utf-8").read().strip() != "꺼짐"
        except Exception:
            self._chain_on = True
        self.chain_var = tk.BooleanVar(value=self._chain_on)
        ttk.Checkbutton(sf3a, style="Small.TCheckbutton", text="🔁2→1", variable=self.chain_var, command=self.toggle_chain).pack(side="left", padx=1)
        self.edit_mode = tk.BooleanVar(value=False)
        ttk.Checkbutton(sf3a, style="Small.TCheckbutton", text="편집", variable=self.edit_mode, command=self._apply_edit_mode).pack(side="right", padx=4)
        self.root.after(100, self._apply_edit_mode)
        self.root.after(300, self._restore_pos)

        cf = ttk.Frame(r)
        cf.grid(row=3, column=0, columnspan=2, sticky="ew", **pad)
        ttk.Button(cf, text="▶ 처음부터 실행 (F10)", command=self.start).pack(side="left", expand=True, fill="x", padx=2)
        ttk.Button(cf, text="⏩ 선택 단계부터 (F9)", command=self.start_from_selected).pack(
            side="left", expand=True, fill="x", padx=2)
        ttk.Button(cf, text="■ 정지 (F8)", command=self.stop).pack(side="left", expand=True, fill="x", padx=2)
        ttk.Button(cf, text="저장", command=self.save).pack(side="left", padx=2)
        ttk.Button(cf, text="불러오기", command=self.load).pack(side="left", padx=2)
        ttk.Button(cf, text="계정목록 열기", command=self.open_accounts).pack(side="left", padx=2)

        warn = ttk.Label(r, text="비상정지: F8 또는 마우스를 화면 왼쪽 위 끝으로 · 이 창은 버튼을 가리지 않게 구석에 두세요",
                         foreground="#c0392b")
        warn.grid(row=4, column=0, columnspan=2, **pad)
        self.edit_frames += [cf, warn]      # 단계 목록(lf)은 항상 보임 — 지금 어느 단계(출석·튜토리얼…)인지 확인용

    def toggle_click_capture(self):
        """직접 게임을 하면서 클릭할 때마다 그 순간 화면을 '장면캡처_수동' 폴더에 저장"""
        from pynput import mouse as _mouse
        if getattr(self, "_cap_listener", None):
            self._cap_listener.stop()
            self._cap_listener = None
            self.cap_btn.configure(text="📸 클릭캡처 꺼짐")
            self.set_status(f"클릭캡처 끝 — {getattr(self, '_cap_n', 0)}장 저장 (장면캡처_수동 폴더)", "#55efc4")
            return
        if self.running:
            messagebox.showinfo("알림", "매크로 실행 중에는 켤 수 없습니다. F8로 멈춘 뒤 켜세요.")
            return
        d = os.path.join(BASE_DIR, "장면캡처_수동")
        os.makedirs(d, exist_ok=True)
        self._cap_n = len([f for f in os.listdir(d) if f.endswith(".png")])

        def save(x, y, raw, m0):
            try:
                img = cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR)
                rc = self._new_client_rect()
                if rc and rc[0] <= x <= rc[2] and rc[1] <= y <= rc[3]:
                    L, T, R, B = rc                          # 게임 창 안을 클릭 → 게임 창만
                else:
                    with mss.mss() as sc:                   # 그 밖 → 클릭한 모니터 전체 (접속기·가입창 등)
                        mon = next((m for m in sc.monitors[1:] if m["left"] <= x < m["left"] + m["width"]
                                    and m["top"] <= y < m["top"] + m["height"]), sc.monitors[1])
                    L, T, R, B = mon["left"], mon["top"], mon["left"] + mon["width"], mon["top"] + mon["height"]
                crop = img[max(0, T - m0["top"]):B - m0["top"], max(0, L - m0["left"]):R - m0["left"]]
                self._cap_n += 1
                name = f"{self._cap_n:04d}_{time.strftime('%H%M%S')}_x{x - L}_y{y - T}.png"
                ok, buf = cv2.imencode(".png", crop)
                if ok:
                    buf.tofile(os.path.join(d, name))
                self.ui(lambda n=self._cap_n: self.set_status(f"📸 클릭캡처 중 — {n}장 저장  (버튼 다시 누르면 끝)", "#74b9ff"))
            except Exception as e:
                self.ui(lambda e=e: self.set_status(f"클릭캡처 저장 실패: {e}", "#ff7675"))

        def on_click(x, y, button, pressed):
            if not pressed or button != _mouse.Button.left:
                return
            try:                                             # 매크로 창 자체를 누른 건 저장 안 함
                rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
                if rx <= x <= rx + self.root.winfo_width() and ry - 40 <= y <= ry + self.root.winfo_height():
                    return
            except Exception:
                pass
            try:
                with mss.mss() as sc:                       # 누르는 순간 화면 (클릭 결과가 반영되기 전)
                    m0 = dict(sc.monitors[0])
                    raw = np.array(sc.grab(m0))
            except Exception:
                return
            threading.Thread(target=save, args=(int(x), int(y), raw, m0), daemon=True).start()
        self._cap_listener = _mouse.Listener(on_click=on_click)
        self._cap_listener.start()
        self.cap_btn.configure(text="📸 클릭캡처 켜짐 (끄기)")
        self.set_status("📸 클릭캡처 켜짐 — 직접 게임을 진행하세요. 왼쪽 클릭마다 화면 저장", "#74b9ff")

    def _restore_pos(self):
        """창 위치 기억: 처음엔 화면 왼쪽 아래, 옮기면 그 자리를 다음에도 씀"""
        fp = os.path.join(BASE_DIR, "창위치.txt")
        try:
            x, y = [int(v) for v in open(fp, encoding="utf-8").read().split(",")[:2]]
        except Exception:
            x, y = 0, max(0, self.root.winfo_screenheight() - 600)
        self.root.geometry(f"+{x}+{y}")
        self._last_pos = (x, y)

        def keep():
            try:
                pos = (self.root.winfo_x(), self.root.winfo_y())
                if pos != getattr(self, "_last_pos", None):
                    self._last_pos = pos
                    with open(fp, "w", encoding="utf-8") as f:
                        f.write(f"{pos[0]},{pos[1]}")
            except Exception:
                pass
            self.root.after(3000, keep)
        self.root.after(3000, keep)

    def _apply_edit_mode(self):
        for fr in self.edit_frames:
            if self.edit_mode.get():
                fr.grid()
            else:
                fr.grid_remove()
        self.status_lbl.configure(font=("맑은 고딕", 11 if self.edit_mode.get() else 9, "bold"),
                                  pady=6 if self.edit_mode.get() else 2, wraplength=0 if self.edit_mode.get() else 460)
        self.root.geometry("")       # 내용에 맞게 창 크기 줄이기

    def switch_scenario(self):
        if self.running:
            messagebox.showinfo("알림", "실행 중에는 바꿀 수 없습니다. F8로 먼저 멈추세요.")
            return
        fn = dict(SCENARIOS)[self.scen_var.get()]
        path = os.path.join(BASE_DIR, fn)
        if not os.path.exists(path):
            messagebox.showwarning("없음", f"{fn} 파일이 폴더에 없습니다.")
            return
        self.load(path)

    def _run_chain(self, which):
        """시나리오2 ↔ 시나리오1 자동 넘어가기"""
        name = SCENARIOS[0][0] if which == "s1" else SCENARIOS[1][0]
        self.scen_var.set(name)
        self.switch_scenario()
        self._chain_mode = which
        self.set_status("🔁 " + ("시나리오2 끝 → 시나리오1(새 계정 만들기) 시작" if which == "s1"
                               else "05시 지남 → 시나리오2(기존 계정 다이아) 시작"), "#74b9ff")
        self._chain_starting = True

        def _go():
            self.start()
            if not self.running:
                # 시작 못 함 (그림 없음 등 알림창) → 기록에 남김
                try:
                    with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + "⛔ 자동 넘어가기: " + name + " 시작 못 함 (매크로 창에 뜬 알림 확인)\n")
                except Exception:
                    pass
        self.root.after(3000, _go)

    def toggle_chain(self):
        self._chain_on = bool(self.chain_var.get())
        try:
            with open(os.path.join(BASE_DIR, "자동연결.txt"), "w", encoding="utf-8") as f:
                f.write("켜짐" if self._chain_on else "꺼짐")
        except Exception:
            pass

    def toggle_auto_capture(self):
        self._auto_cap = not getattr(self, "_auto_cap", False)
        self.autocap_btn.configure(text="🖼 자동캡처 켜짐" if self._auto_cap else "🖼 자동캡처 꺼짐")
        try:
            with open(os.path.join(BASE_DIR, "자동캡처설정.txt"), "w", encoding="utf-8") as f:
                f.write("켜짐" if self._auto_cap else "꺼짐")
        except Exception:
            pass
        self.set_status("🖼 자동캡처 켜짐 — 매크로가 누를 때마다 화면 저장 (장면캡처_자동 폴더)" if self._auto_cap
                        else "🖼 자동캡처 꺼짐 — 매크로 클릭 화면을 저장하지 않음", "#74b9ff")

    def open_capture_dir(self):
        """클릭캡처(손으로 누른 화면) 폴더 → 없으면 자동캡처 폴더 → 없으면 매크로 폴더"""
        for name in ("장면캡처_수동", "장면캡처_자동"):
            path = os.path.join(BASE_DIR, name)
            if os.path.isdir(path):
                if sys.platform == "win32":
                    os.startfile(path)
                return
        if sys.platform == "win32":
            os.startfile(BASE_DIR)

    def _open_file(self, name):
        path = os.path.join(BASE_DIR, name)
        if not os.path.exists(path):
            messagebox.showinfo("알림", f"아직 {name} 파일이 없습니다.")
        elif sys.platform == "win32":
            os.startfile(path)

    def ui(self, fn):
        self.ui_q.put(fn)

    def _poll_ui(self):
        try:
            while True:
                self.ui_q.get_nowait()()
        except queue.Empty:
            pass
        try:
            self.win_rect = (self.root.winfo_rootx(), self.root.winfo_rooty(),
                             self.root.winfo_width(), self.root.winfo_height())
        except tk.TclError:
            pass
        self.root.after(50, self._poll_ui)

    def set_status(self, text, color="#dfe6e9"):
        self.status.set(text)
        self.status_lbl.config(bg=color)

    def refresh_list(self, current=None, keep_sel=True):
        sel = self.selected_index() if keep_sel else None
        self.tree.delete(*self.tree.get_children())
        for i, s in enumerate(self.steps):
            tags = []
            if i == current:
                tags.append("current")
            if any(req and not img_exists((f)) for _, f, req in step_images(s)) or pos_missing(s) \
                    or (s["type"] == "watch" and any(rule_missing(r) for r in s.get("rules", []))) \
                    or (s["type"] == "smart" and (smart_needs_rec(s) or
                                                  any(rule_missing(r) for rs in smart_rule_sets(s) for r in rs))):
                tags.append("missing")
            grp = s.get("group") if s["type"] == "smart" else None
            if grp:
                tags.append("group")
            self.tree.insert("", "end", iid=str(i),
                             values=(i + 1, ("■ " + grp) if grp else STEP_NAMES[s["type"]], describe(s)),
                             tags=tags)
            # 스마트 단계 아래에 퀘스트 순서(진행도)를 한 줄씩 보여줌
            for k, line in enumerate(step_sub_lines(s)):
                st_tags = ["sub"]
                mark = getattr(self, "_stage_mark", None)
                if mark and mark[0] == i and mark[1] == line[1]:
                    st_tags.append("stage_now")
                self.tree.insert("", "end", iid=f"s{i}_{k}", values=("", "", f"      {line[0]}"), tags=st_tags)
        if current is not None and current < len(self.steps):
            self.tree.see(str(current))
        elif sel is not None and sel < len(self.steps):
            self.tree.selection_set(str(sel))

    def selected_index(self):
        sel = self.tree.selection()
        return _row_index(sel[0]) if sel else None

    def selected_indices(self):
        return sorted({_row_index(i) for i in self.tree.selection()})

    def _select(self, idxs):
        ids = [str(i) for i in idxs if 0 <= i < len(self.steps)]
        if ids:
            self.tree.selection_set(ids)
            self.tree.focus(ids[0])
            self.tree.see(ids[0])

    # ================= 단계 편집 =================
    def make_default(self):
        if self.running:
            return
        if self.steps and not messagebox.askyesno("확인", "지금 단계를 지우고 기본 시나리오로 바꿀까요?"):
            return
        self.steps = [dict(s) for s in DEFAULT_SCENARIO]
        self.refresh_list(keep_sel=False)
        self.set_status("빨간 단계를 하나씩 선택 → [📷 선택 단계 이미지 지정]", "#ffeaa7")

    def convert_protected(self):
        """캡처가 막힌 회원가입/로그인 창의 이미지 단계를 좌표 클릭으로 바꿈 (나머지는 그대로)"""
        if self.running:
            return
        new, changed = [], 0
        for st in self.steps:
            if st["type"] in IMAGE_STEPS and st.get("image") in PROTECTED_TO_POS:
                memo = PROTECTED_TO_POS[st["image"]]
                new.append(pos_step(memo))
                changed += 1
                if st["image"] == "04_가입하기버튼.png":
                    new.append({"type": "sleep", "seconds": 2.0, "memo": "가입 처리 기다림"})
                continue
            if st["type"] == "click_if" and st.get("image") == "05_가입완료_확인.png":
                new.append({"type": "key", "key": "enter", "memo": "가입완료 팝업 닫기 (없으면 이 단계 삭제)"})
                changed += 1
                continue
            new.append(st)
            if st["type"] in IMAGE_STEPS and st.get("image") == "01_회원가입버튼.png":
                new.append({"type": "sleep", "seconds": 1.5, "memo": "회원가입 창 뜨는 시간"})
        if not changed:
            messagebox.showinfo("알림", "바꿀 단계가 없습니다. (이미 좌표 방식이거나 이름이 다른 단계)")
            return
        # 같은 대기 단계가 이미 있으면 중복 제거
        cleaned = []
        for st in new:
            if cleaned and st["type"] == "sleep" and cleaned[-1]["type"] == "sleep" \
                    and st.get("memo") == cleaned[-1].get("memo"):
                continue
            cleaned.append(st)
        self.steps = cleaned
        self.refresh_list(keep_sel=False)
        first = next((j for j, st in enumerate(self.steps) if pos_missing(st)), None)
        if first is not None:
            self._select([first])
        self.set_status(f"{changed}개 단계를 바꿈 — 게임에서 회원가입 창을 열고, 각 칸 위에 마우스 올리고 F4",
                        "#ffeaa7")

    # ================= 규칙 반복 편집 =================
    def add_watch(self):
        st = new_watch()
        self.add_step(st)
        self.edit_watch(st)

    def edit_watch(self, s):
        for r in s.get("rules", []):
            norm_rule(r)
        d = tk.Toplevel(self.root)
        d.title("규칙 반복 — 위에서부터 확인해서, 조건이 맞는 첫 규칙을 실행")
        d.attributes("-topmost", True)
        lb = tk.Listbox(d, width=92, height=16, activestyle="none", exportselection=False,
                        font=("맑은 고딕", 9))
        lb.grid(row=0, column=0, rowspan=2, sticky="nsew", padx=8, pady=6)
        info = tk.StringVar()
        ttk.Label(d, textvariable=info, foreground="#2d3436", justify="left", wraplength=640).grid(
            row=2, column=0, sticky="w", padx=8)

        def mark(sp):
            if not sp:
                return "-"
            return "✔" if img_exists(sp.get("image", "")) else "✖"

        def line(i, r):
            parts = [f"보이면:{mark(r['when'])}"]
            if r["target"]:
                parts.append(f"누를것:{mark(r['target'])}")
            if r["unless"]:
                bad = sum(1 for u in r["unless"] if not img_exists(u.get("image", "")))
                parts.append(f"건너뜀:{len(r['unless'])}개" + (f"(✖{bad})" if bad else ""))
            if r["use_click_at"]:
                parts.append("좌표:" + ("✔" if r["click_at"] else "✖"))
            if r.get("hold_key"):
                parts.append(f"키유지:{r['hold_key']}")
            if r["max_tries"] > 0:
                ok = "✔" if (r["fallback_at"] or r["fallback_use_walk"]) else "✖"
                parts.append(f"{r['max_tries']}번 안되면 이동:{ok}")
            if r["finish"]:
                parts.append("→끝")
            warn = "⚠ " if rule_missing(r) else ""
            return f"{i + 1:>2}. {warn}{r['memo']}   [{' · '.join(parts)} · 쿨타임 {r['cooldown']}초]"

        def refresh(sel=None):
            lb.delete(0, "end")
            for i, r in enumerate(s["rules"]):
                lb.insert("end", line(i, r))
                if rule_missing(r):
                    lb.itemconfig(i, fg="#d63031")
            if sel is not None and 0 <= sel < len(s["rules"]):
                lb.selection_set(sel)
                lb.see(sel)
            show_info()
            self.refresh_list()

        def cur():
            sel = lb.curselection()
            return sel[0] if sel else None

        def show_info(*_):
            i = cur()
            if i is None:
                info.set("규칙을 선택하세요.")
                return
            r = s["rules"][i]

            def nm(sp):
                return sp["image"] if sp and sp.get("image") else "(없음)"
            txt = f"[보이면] {nm(r['when'])}"
            if r["target"]:
                txt += f"   [누를 것] {nm(r['target'])}"
            if r["unless"]:
                txt += "   [건너뜀] " + ", ".join(nm(u) for u in r["unless"])
            if r["use_click_at"]:
                txt += f"   [좌표] {r['click_at'] or '지정 안 됨'}"
            if r.get("hold_key"):
                txt += f"   [키 유지] {r['hold_key']} {r['hold_sec']}초"
            lines = []
            label = {"when": "보이면", "target": "누를 것"}
            for k, sp in rule_specs(r):
                f = sp.get("image", "")
                if img_exists(f):
                    continue
                name = label.get(k, "건너뜀")
                # 같은 그림을 [보이면]/[누를 것]으로 쓰는 다른 규칙 찾기
                where = [f"{j + 1}번 [{label[kk]}]" for j, o in enumerate(s["rules"]) if o is not r
                         for kk in ("when", "target") if o[kk] and o[kk].get("image") == f]
                hint = f" → {', '.join(where)}에서 지정하면 같이 채워짐" if where else " → 이 규칙에서 📷로 지정"
                lines.append(f"✖ [{name}] {f or '(이름 없음)'} 없음{hint}")
            if r["use_click_at"] and not r["click_at"]:
                lines.append("✖ 좌표 없음 → 📍 좌표 지정")
            if r["max_tries"] > 0 and not r["fallback_at"] and not r["fallback_use_walk"]:
                lines.append("✖ 막히면 이동할 좌표 없음 → 📍 막히면 이동할 좌표")
            if lines:
                txt += "\n" + "\n".join(lines)
            info.set(txt)
        lb.bind("<<ListboxSelect>>", show_info)

        def capture_slot(slot, ask_point):
            i = cur()
            if i is None:
                messagebox.showinfo("알림", "규칙을 먼저 선택하세요.", parent=d)
                return
            r = s["rules"][i]
            if slot == "unless_new":
                sp = spec()
            else:
                sp = r[slot] or spec()
            base = os.path.splitext(sp.get("image", ""))[0] or \
                "규_" + "".join(c for c in r["memo"] if c.isalnum())[:12] + "_" + \
                {"when": "보이면", "target": "누를것", "unless_new": "건너뜀"}[slot]
            d.withdraw()
            self._watch_dialog = d

            def done(fname, ox=0, oy=0, ax=None, ay=None):
                d.deiconify()
                sp["image"] = fname
                sp["offset_x"], sp["offset_y"] = ox, oy
                if ask_point and ax is not None and not sp.get("free"):
                    sp["pos"] = [ax - ox, ay - oy]      # 이미지 중심 위치 (그 근처에서만 찾음)
                    sp["radius"] = 80
                if slot == "unless_new":
                    r["unless"].append(sp)
                else:
                    r[slot] = sp
                refresh(i)
            hint = {"when": "이게 보이면", "target": "누를 것", "unless_new": "이게 보이면 건너뜀"}[slot]
            self._start_capture(done, default_name=base, hint=f"{r['memo']} — {hint}", ask_point=ask_point)

        def capture_unless_existing():
            # 건너뜀 슬롯 중 이미지 없는 것부터 채우기
            i = cur()
            if i is None:
                return
            r = s["rules"][i]
            empty = [u for u in r["unless"] if not img_exists(u.get("image", ""))]
            if not empty:
                capture_slot("unless_new", False)
                return
            u = empty[0]
            d.withdraw()
            self._watch_dialog = d

            def done(fname, *a):
                d.deiconify()
                u["image"] = fname
                refresh(i)
            self._start_capture(done, default_name=os.path.splitext(u["image"])[0] or "규_건너뜀",
                                hint=f"{r['memo']} — 이게 보이면 건너뜀", ask_point=False)

        def set_click_at(fallback=False):
            i = cur()
            if i is None:
                return
            r = s["rules"][i]
            d.withdraw()
            self.root.withdraw()

            def tick(n):
                if n > 0:
                    self.root.after(1000, lambda: tick(n - 1))
                    return
                x, y = self.ms.position
                if fallback:
                    r["fallback_at"] = [int(x), int(y)]
                else:
                    r["click_at"] = [int(x), int(y)]
                    r["use_click_at"] = True
                self.root.deiconify()
                d.deiconify()
                refresh(i)
            messagebox.showinfo("좌표 지정", "확인을 누르고 5초 안에 누를 곳에 마우스를 올려 두세요.", parent=d)
            tick(5)

        def clear(slot):
            i = cur()
            if i is None:
                return
            r = s["rules"][i]
            if slot == "unless":
                r["unless"] = []
            elif slot == "click_at":
                r["use_click_at"], r["click_at"] = False, None
            else:
                r[slot] = None
            refresh(i)

        def settings():
            i = cur()
            if i is None:
                return
            r = s["rules"][i]
            e = tk.Toplevel(d)
            e.title(f"규칙 {i + 1} 설정")
            e.attributes("-topmost", True)
            e.grab_set()
            rows = [("이름", "memo", str, r["memo"]), ("쿨타임(초)", "cooldown", float, r["cooldown"]),
                    ("클릭 횟수 (1/2)", "clicks", int, r["clicks"]),
                    ("[보이면] 정확도", "w_thr", float, (r["when"] or spec())["threshold"]),
                    ("[보이면] 위치 범위 ±px (0=전체)", "w_rad", int, (r["when"] or spec())["radius"]),
                    ("[누를 것] 정확도", "t_thr", float, (r["target"] or spec())["threshold"]),
                    ("[누를 것] 위치 범위 ±px (0=전체)", "t_rad", int, (r["target"] or spec())["radius"]),
                    ("키 누르고 있기 (예: w+a, 비우면 안 씀)", "hold_key", str, r.get("hold_key", "")),
                    ("키 누르는 시간(초)", "hold_sec", float, r.get("hold_sec", 1.0)),
                    ("몇 번 눌러도 진행 안 되면 이동 (0=안 씀)", "max_tries", int, r.get("max_tries", 0)),
                    ("그때 이동 좌표 클릭 횟수", "fallback_times", int, r.get("fallback_times", 2)),
                    ("최대 실행 횟수 (0=무제한)", "max_fires", int, r.get("max_fires", 0)),
                    ("이 규칙 다음에만 (규칙 이름, 비우면 상관없음)", "after_rule", str, r.get("after_rule", ""))]
            vs = []
            for k, (lab, key, typ, val) in enumerate(rows):
                ttk.Label(e, text=lab).grid(row=k, column=0, sticky="w", padx=8, pady=2)
                v = tk.StringVar(value=str(val))
                ttk.Entry(e, textvariable=v, width=28 if typ is str else 8).grid(row=k, column=1, sticky="w",
                                                                                padx=8, pady=2)
                vs.append((key, typ, v))
            fin = tk.BooleanVar(value=r["finish"])
            ttk.Checkbutton(e, text="이 규칙을 실행하면 규칙 반복을 끝내고 다음 단계로", variable=fin).grid(
                row=len(rows), column=0, columnspan=2, sticky="w", padx=8)

            def ok():
                try:
                    vals = {key: typ(v.get()) for key, typ, v in vs}
                    if vals["hold_key"]:
                        parse_key_combo(vals["hold_key"])
                except ValueError as ex:
                    messagebox.showerror("오류", f"값을 확인하세요.\n{ex}", parent=e)
                    return
                r["memo"], r["cooldown"], r["clicks"] = vals["memo"], vals["cooldown"], vals["clicks"]
                r["hold_key"], r["hold_sec"] = vals["hold_key"], vals["hold_sec"]
                r["max_tries"], r["fallback_times"] = vals["max_tries"], vals["fallback_times"]
                r["max_fires"], r["after_rule"] = vals["max_fires"], vals["after_rule"].strip()
                for slot, tk_, rk in (("when", "w_thr", "w_rad"), ("target", "t_thr", "t_rad")):
                    if r[slot]:
                        r[slot]["threshold"] = vals[tk_]
                        r[slot]["radius"] = vals[rk] if r[slot].get("pos") else 0
                r["finish"] = bool(fin.get())
                e.destroy()
                refresh(i)
            ttk.Button(e, text="확인", command=ok).grid(row=len(rows) + 1, column=0, columnspan=2, pady=6)

        def add_rule():
            memo = simpledialog.askstring("규칙 추가", "규칙 이름 (예: 대화 끝내기 누르기)", parent=d)
            if memo:
                i = cur()
                pos = len(s["rules"]) if i is None else i + 1
                s["rules"].insert(pos, new_rule(memo, ""))
                refresh(pos)

        def delete_rule():
            i = cur()
            if i is not None and messagebox.askyesno("삭제", f"'{s['rules'][i]['memo']}' 규칙을 지울까요?", parent=d):
                del s["rules"][i]
                refresh(min(i, len(s["rules"]) - 1))

        def move(dlt):
            i = cur()
            if i is None or not 0 <= i + dlt < len(s["rules"]):
                return
            s["rules"][i], s["rules"][i + dlt] = s["rules"][i + dlt], s["rules"][i]
            refresh(i + dlt)

        def set_end():
            d.withdraw()
            self._watch_dialog = d

            def done(fname, *a):
                d.deiconify()
                s["end_image"] = fname
                refresh(cur())
            self._start_capture(done, default_name=time.strftime("끝표시_%m%d_%H%M%S"), hint="끝 표시",
                                ask_point=False)

        bf = ttk.Frame(d)
        bf.grid(row=0, column=1, sticky="n", padx=6, pady=6)
        btns = [("📷 [보이면] 지정", lambda: capture_slot("when", True)),
                ("📷 [누를 것] 지정", lambda: capture_slot("target", True)),
                ("📷 [건너뜀] 지정/추가", capture_unless_existing),
                ("📍 좌표 지정 (5초 뒤 마우스)", set_click_at),
                ("📍 막히면 이동할 좌표 (5초 뒤)", lambda: set_click_at(fallback=True)),
                None,
                ("[누를 것] 비우기", lambda: clear("target")),
                ("[건너뜀] 비우기", lambda: clear("unless")),
                ("좌표 비우기", lambda: clear("click_at")),
                ("⚙ 설정 (더블클릭)", settings),
                None,
                ("+ 규칙 추가", add_rule), ("▲ 위로", lambda: move(-1)), ("▼ 아래로", lambda: move(1)),
                ("삭제", delete_rule),
                None,
                ("📷 끝 표시 지정", set_end), ("끝 표시 지우기", lambda: (s.__setitem__("end_image", ""),
                                                                   refresh(cur())))]
        for b in btns:
            if b is None:
                ttk.Separator(bf).pack(fill="x", pady=3)
            else:
                ttk.Button(bf, text=b[0], command=b[1]).pack(fill="x", pady=1)
        lb.bind("<Double-1>", lambda e: settings())

        of = ttk.Frame(d)
        of.grid(row=3, column=0, columnspan=2, sticky="w", padx=8, pady=4)
        opts = [("최대 시간(분)", "max_minutes", float), ("아무 규칙도 안 맞으면 중단(초)", "idle_seconds", float),
                ("클릭 후 대기(초)", "after_click", float), ("메모", "memo", str)]
        ovs = []
        for k, (lab, key, typ) in enumerate(opts):
            ttk.Label(of, text=lab).grid(row=k // 2, column=(k % 2) * 2, sticky="w", pady=1, padx=(0, 4))
            v = tk.StringVar(value=str(s.get(key, "")))
            ttk.Entry(of, textvariable=v, width=26 if typ is str else 8).grid(row=k // 2, column=(k % 2) * 2 + 1,
                                                                             sticky="w", padx=(0, 16))
            ovs.append((key, typ, v))
        end_lbl = tk.StringVar(value=f"끝 표시: {s.get('end_image') or '없음'}")
        ttk.Label(of, textvariable=end_lbl, foreground="#0984e3").grid(row=2, column=0, columnspan=4, sticky="w")

        def close():
            try:
                for key, typ, v in ovs:
                    s[key] = typ(v.get())
            except ValueError:
                messagebox.showerror("오류", "숫자를 확인하세요.", parent=d)
                return
            self._watch_dialog = None
            d.destroy()
            self.refresh_list()
        ttk.Button(d, text="확인 (닫기)", command=close).grid(row=4, column=0, columnspan=2, pady=6)
        d.protocol("WM_DELETE_WINDOW", close)
        refresh(0)

    def add_step(self, step):
        if self.running:
            return
        sel = self.selected_indices()
        pos = len(self.steps) if not sel else sel[-1] + 1
        self.steps.insert(pos, step)
        self.refresh_list(keep_sel=False)
        self.tree.selection_set(str(pos))
        self.tree.see(str(pos))

    def add_text_step(self):
        t = simpledialog.askstring("글자 입력", "입력할 글자", parent=self.root)
        if t:
            self.add_step({"type": "type_text", "text": t})

    def add_key_step(self):
        t = simpledialog.askstring("키 누르기", "예: enter / tab / esc / space / ctrl+a", parent=self.root)
        if t:
            try:
                parse_key_combo(t)
            except ValueError as e:
                messagebox.showerror("오류", str(e))
                return
            self.add_step({"type": "key", "key": t})

    def add_sleep_step(self):
        v = simpledialog.askfloat("대기", "몇 초 기다릴까요?", parent=self.root, minvalue=0, initialvalue=1.0)
        if v is not None:
            self.add_step({"type": "sleep", "seconds": v})

    def move_step(self, d):
        """선택한 단계들을 한 칸씩 위(-1)/아래(+1)로 (여러 개 선택 가능)"""
        sel = self.selected_indices()
        if not sel or self.running:
            return
        if (d < 0 and sel[0] == 0) or (d > 0 and sel[-1] == len(self.steps) - 1):
            return   # 끝에 닿으면 멈춤 (순서 유지)
        order = sel if d < 0 else list(reversed(sel))
        for i in order:
            self.steps[i], self.steps[i + d] = self.steps[i + d], self.steps[i]
        self.refresh_list(keep_sel=False)
        self._select([i + d for i in sel])

    def delete_step(self):
        sel = self.selected_indices()
        if not sel or self.running:
            return
        if len(sel) > 1 and not messagebox.askyesno("삭제", f"선택한 {len(sel)}개 단계를 삭제할까요?"):
            return
        for i in reversed(sel):
            del self.steps[i]
        self.refresh_list(keep_sel=False)
        self._select([min(sel[0], len(self.steps) - 1)])

    def edit_step(self):
        idx = self.selected_index()
        if idx is None or self.running:
            return
        s = self.steps[idx]
        t = s["type"]
        if t == "watch":
            self.edit_watch(s)
            return
        if t == "smart":
            self.edit_smart(s)
            return
        fields = [("메모", "memo", str, s.get("memo", ""))]
        if t in IMAGE_STEPS:
            if s.get("pos"):
                fields += [("위치 확인 범위 ±px (0=전체화면)", "radius", int, s.get("radius", 120))]
            fields += [("최대 기다림(초)", "timeout", float, s.get("timeout", 20)),
                       ("정확도 0.5~0.99", "threshold", float, s.get("threshold", 0.85)),
                       ("클릭 위치 보정 X(px)", "offset_x", int, s.get("offset_x", 0)),
                       ("클릭 위치 보정 Y(px)", "offset_y", int, s.get("offset_y", 0))]
        elif t == "type_text":
            fields.append(("입력할 글자", "text", str, s.get("text", "")))
        elif t == "key":
            fields.append(("키", "key", str, s.get("key", "")))
        elif t == "sleep":
            fields.append(("초", "seconds", float, s.get("seconds", 1)))
        elif t == "clear":
            fields.append(("백스페이스 횟수", "count", int, s.get("count", 30)))
        elif t == "click_pos":
            fields += [("X", "x", int, "" if s.get("x") is None else s["x"]), ("Y", "y", int, "" if s.get("y") is None else s["y"])]
        elif t == "check_error":
            goto_no = self._find_step_by_image(s.get("goto_image", ""))
            fields += [("최대 기다림(초)", "timeout", float, s.get("timeout", 20)),
                       ("정확도 0.5~0.99", "threshold", float, s.get("threshold", 0.85)),
                       ("최대 재시도 횟수", "max_retries", int, s.get("max_retries", 10)),
                       ("실패 시 돌아갈 단계 번호", "_goto_no", int, (goto_no + 1) if goto_no is not None else "")]

        d = tk.Toplevel(self.root)
        d.title(f"{idx + 1}단계 수정 — {STEP_NAMES[t]}")
        d.attributes("-topmost", True)
        d.grab_set()
        vars_ = []
        for i, (lab, key, typ, val) in enumerate(fields):
            ttk.Label(d, text=lab).grid(row=i, column=0, sticky="w", padx=8, pady=3)
            v = tk.StringVar(value=str(val))
            ttk.Entry(d, textvariable=v, width=40 if typ is str else 10).grid(row=i, column=1, sticky="w",
                                                                             padx=8, pady=3)
            vars_.append((key, typ, v))
        dbl = tk.BooleanVar(value=s.get("clicks", 1) == 2)
        fb = tk.BooleanVar(value=s.get("fallback", False))
        if t in ("click", "click_if") and s.get("pos"):
            ttk.Checkbutton(d, text="못 찾으면 녹화 좌표로 클릭 (그 자리가 비슷할 때만, 유사도 0.6↑)",
                            variable=fb).grid(row=len(fields) + 2, column=0, columnspan=2, sticky="w", padx=8)
        if t in ("click", "click_if", "click_pos"):
            ttk.Checkbutton(d, text="더블클릭", variable=dbl).grid(row=len(fields), column=0, columnspan=2)

        def ok():
            try:
                for key, typ, v in vars_:
                    if key == "_goto_no":
                        no = int(v.get()) - 1
                        if not (0 <= no < len(self.steps)) or self.steps[no]["type"] not in IMAGE_STEPS:
                            raise ValueError("돌아갈 단계는 '이미지 클릭' 단계 번호여야 합니다")
                        s["goto_image"] = self.steps[no]["image"]
                        continue
                    s[key] = typ(v.get())
                if t == "key":
                    parse_key_combo(s["key"])
                if t in IMAGE_STEPS or t == "check_error":
                    s["threshold"] = min(max(s["threshold"], 0.3), 0.999)
                if t in ("click", "click_if", "click_pos"):
                    s["clicks"] = 2 if dbl.get() else 1
                if s.get("pos"):
                    s["fallback"] = bool(fb.get())
            except ValueError as e:
                messagebox.showerror("오류", f"값을 확인하세요.\n{e}", parent=d)
                return
            d.destroy()
            self.refresh_list()
        ttk.Button(d, text="확인", command=ok).grid(row=len(fields) + 3, column=0, columnspan=2, pady=6)

    # ================= 캡처 =================
    def capture_new(self, step_type, delay=None):
        if self.running:
            return
        def done(fname, ox=0, oy=0, *_):
            st = img("", fname, t=step_type, timeout=5 if step_type == "click_if" else 20)
            st["offset_x"], st["offset_y"] = ox, oy
            self.add_step(st)
        self._start_capture(done, delay=delay, ask_point=step_type != "wait_img")

    def _find_step_by_image(self, image):
        for i, st in enumerate(self.steps):
            if st["type"] in IMAGE_STEPS and st.get("image") == image:
                return i
        return None

    def _choose_slot(self, s, then):
        d = tk.Toplevel(self.root)
        d.title("어떤 이미지를 지정할까요?")
        d.attributes("-topmost", True)
        d.grab_set()
        for key, desc, req in ERROR_SLOTS:
            ok = img_exists((s.get(key, "")))
            txt = f"{'✔' if ok else '✖'}  {desc}"
            ttk.Button(d, text=txt, width=42,
                       command=lambda k=key, h=desc: (d.destroy(), then(k, h))).pack(padx=10, pady=3)
        ttk.Label(d, text="에러 메시지는 게임에서 실제로 한 번 띄워서 캡처하세요",
                  foreground="#636e72").pack(padx=10, pady=6)

    def recapture_selected(self, delay=None, reuse=False):
        idx = self.selected_index()
        if idx is None or self.running or not step_images(self.steps[idx]):
            messagebox.showinfo("알림", "이미지 단계를 먼저 선택하세요.")
            return
        s = self.steps[idx]
        if s["type"] == "watch":
            self.edit_watch(s)
            return
        if s["type"] == "smart":
            self.edit_smart(s)
            return
        if s["type"] == "check_error":
            def capture_slot(key, hint):
                def done_slot(fname, ox=0, oy=0, *_):
                    s[key] = fname
                    self.refresh_list()
                    self.set_status(f"지정 완료: {hint}", "#55efc4")
                self._start_capture(done_slot, default_name=os.path.splitext(s.get(key, ""))[0], hint=hint,
                                    delay=delay)
            self._choose_slot(s, capture_slot)
            return

        def done(fname, ox=0, oy=0, ax=None, ay=None):
            s["image"] = fname
            s["offset_x"], s["offset_y"] = ox, oy
            if s.get("pos") and ax is not None:
                s["pos"] = [int(ax), int(ay)]   # 크로스체크 좌표도 새 위치로
            self.refresh_list(keep_sel=False)
            self._select([idx])   # 지정한 그 단계만 (다음 단계로 넘어가지 않음)
            self.set_status(f"{idx + 1}단계 이미지 지정 완료 ✔", "#55efc4")

        hint = f"{idx + 1}단계: {s.get('memo', '')}"
        if reuse and getattr(self, "_last_shot", None):
            shot, mon = self._last_shot
            self.root.withdraw()
            self._do_capture(done, os.path.splitext(s.get("image", ""))[0],
                             hint + "  (같은 화면 계속 — 이 화면에 없으면 ESC)", shot, mon,
                             s["type"] != "wait_img")
            return
        self._start_capture(done, default_name=os.path.splitext(s.get("image", ""))[0],
                            hint=hint, delay=delay, ask_point=s["type"] != "wait_img")

    def _start_capture(self, on_done, default_name="", hint="", delay=None, ask_point=False):
        if delay is None:
            try:
                delay = max(0, int(self.cap_delay.get()))
            except (tk.TclError, ValueError):
                delay = 0
        # 예전처럼: 이 창을 '바로' 숨겨서 포커스를 게임에 돌려준 뒤 찍음
        # (대기 시간을 주면 숨은 상태로 기다림 → 그동안 게임에서 ≡ 메뉴 같은 팝업을 열면 됨)
        self.root.withdraw()
        wait_ms = 350 + max(0, delay) * 1000
        self.root.after(wait_ms, lambda: self._grab_and_select(on_done, default_name, hint, ask_point))

    def _grab_and_select(self, on_done, default_name, hint, ask_point=False):
        with mss.mss() as sct:
            mon = sct.monitors[0]
            shot = cv2.cvtColor(np.array(sct.grab(mon)), cv2.COLOR_BGRA2BGR)
        self._last_shot = (shot, mon)
        self.root.withdraw()
        self._do_capture(on_done, default_name, hint, shot, mon, ask_point)

    def _do_capture(self, on_done, default_name, hint, shot, mon, ask_point=False):
        import base64
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.geometry(f"{mon['width']}x{mon['height']}+{mon['left']}+{mon['top']}")
        top.attributes("-topmost", True)
        cv = tk.Canvas(top, cursor="cross", highlightthickness=0, bg="black")
        cv.pack(fill="both", expand=True)
        # 찍어둔 화면을 멈춘 사진으로 보여줌 (팝업이 닫혀도 상관없음)
        ok, buf = cv2.imencode(".png", shot)
        photo = tk.PhotoImage(data=base64.b64encode(buf.tobytes()))
        top._photo = photo
        cv.create_image(0, 0, image=photo, anchor="nw")
        msg = f"[{hint}] " if hint else ""
        cv.create_rectangle(0, 0, mon["width"], 70, fill="black", stipple="gray50", outline="")
        banner = cv.create_text(mon["width"] // 2, 35,
                                text=f"{msg}① 매번 똑같이 보이는 부분을 드래그 (취소: ESC)",
                                fill="white", font=("맑은 고딕", 18, "bold"))
        st = {"x": 0, "y": 0, "rect": None, "phase": "select", "box": None}

        def finish(result=None):
            top.destroy()
            self.root.deiconify()
            if result:
                on_done(*result)
            else:
                self.set_status("캡처 취소", "#dfe6e9")
                wd = getattr(self, "_watch_dialog", None)
                if wd is not None:
                    try:
                        wd.deiconify()
                    except tk.TclError:
                        pass

        def save(px=None, py=None):
            x1, y1, x2, y2 = st["box"]
            cx, cy = x1 + (x2 - x1) // 2, y1 + (y2 - y1) // 2
            ox, oy = (0, 0) if px is None else (px - cx, py - cy)
            top.attributes("-alpha", 0.0)
            name = default_name
            if not name:
                name = simpledialog.askstring("이름", "이미지 이름", parent=top,
                                              initialvalue=time.strftime("img_%m%d_%H%M%S"))
            if not name:
                finish()
                return
            fname = "".join(c for c in name if c not in '\\/:*?"<>|') + ".png"
            imwrite(img_path(fname), shot[y1:y2, x1:x2])
            finish((fname, int(ox), int(oy), mon["left"] + cx + int(ox), mon["top"] + cy + int(oy)))

        def press(e):
            if st["phase"] == "point":
                cv.create_oval(e.x - 6, e.y - 6, e.x + 6, e.y + 6, outline="yellow", width=3)
                top.update()
                save(e.x, e.y)
                return
            st["x"], st["y"] = e.x, e.y
            st["rect"] = cv.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=2)

        def drag(e):
            if st["phase"] == "select" and st["rect"]:
                cv.coords(st["rect"], st["x"], st["y"], e.x, e.y)

        def release(e):
            if st["phase"] != "select":
                return
            x1, x2 = sorted((st["x"], e.x))
            y1, y2 = sorted((st["y"], e.y))
            if x2 - x1 < 6 or y2 - y1 < 6:
                finish()
                return
            st["box"] = (x1, y1, x2, y2)
            if not ask_point:
                save()
                return
            # ② 실제로 클릭할 지점 고르기 (영역 밖도 가능: 예) '아이디' 글자를 찍고 옆의 입력칸 클릭)
            st["phase"] = "point"
            cv.itemconfigure(banner, text=f"{msg}② 실제로 클릭할 지점을 찍으세요  (Enter·우클릭 = 선택 영역 가운데)")

        cv.bind("<ButtonPress-1>", press)
        cv.bind("<B1-Motion>", drag)
        cv.bind("<ButtonRelease-1>", release)
        cv.bind("<ButtonPress-3>", lambda e: save() if st["phase"] == "point" else None)
        top.bind("<Return>", lambda e: save() if st["phase"] == "point" else None)
        top.bind("<Escape>", lambda e: finish())
        top.focus_force()

    def test_find(self):
        idx = self.selected_index()
        if idx is None or self.steps[idx]["type"] not in IMAGE_STEPS:
            messagebox.showinfo("알림", "이미지 단계를 선택하세요.")
            return
        s = self.steps[idx]
        tpl = imread_gray(img_path(s["image"]))
        if tpl is None:
            messagebox.showerror("오류", "이 단계는 아직 이미지가 지정되지 않았습니다.")
            return
        ox, oy = s.get("offset_x", 0), s.get("offset_y", 0)
        if s.get("pos") and s.get("radius", 120) > 0:
            x, y, score = find_near(tpl, s.get("threshold", 0.85), s["pos"][0] - ox, s["pos"][1] - oy,
                                    s.get("radius", 120))
        else:
            x, y, score = find_on_screen(tpl, s.get("threshold", 0.85))
        if x is None:
            self.set_status(f"못 찾음 (최고 일치도 {score:.2f})", "#fab1a0")
        else:
            self.ms.position = (x + s.get("offset_x", 0), y + s.get("offset_y", 0))
            self.set_status(f"찾음! 일치도 {score:.2f} — 마우스를 옮겨둠", "#55efc4")

    # ================= 실행 =================
    def _on_key(self, key):
        if key == keyboard.Key.f7:
            self.ui(self.toggle_teach)
            return
        # F4 (좌표 클릭 지정) 핫키는 뺌 — 실수로 눌러 좌표가 바뀌는 일 방지
        if key == keyboard.Key.f6 and self.collecting:
            threading.Thread(target=self._save_scene, daemon=True).start()   # 포커스 안 건드리고 저장
            return
        if key == keyboard.Key.f6:
            if not self.teaching and not self.running:
                self.ui(lambda: self.recapture_selected(delay=0))
            return
        if self.teaching and key not in (keyboard.Key.f8, keyboard.Key.f9, keyboard.Key.f10):
            self.teach_q.put(("key", key))
            return
        if key == keyboard.Key.f8:
            self.ui(self.stop)
        elif key == keyboard.Key.f10:
            self.ui(self.start)
        elif key == keyboard.Key.f9:
            self.ui(self.start_from_selected)

    def _record_pos(self, x, y):
        sel = self.selected_indices()
        if len(sel) == 1 and self.steps[sel[0]]["type"] == "click_pos":
            i = sel[0]
            st = self.steps[i]
            st["x"], st["y"] = x, y
            self.refresh_list(keep_sel=False)
            nxt = next((j for j in range(i + 1, len(self.steps)) if pos_missing(self.steps[j])), None)
            if nxt is not None:
                self._select([nxt])
                self.set_status(f"{i + 1}단계 좌표 저장 ✔  다음: {nxt + 1}단계 '{self.steps[nxt].get('memo', '')}' "
                                f"위에 마우스 올리고 F4", "#ffeaa7")
            else:
                self._select([i])
                self.set_status(f"{i + 1}단계 좌표 ({x}, {y}) 저장 ✔", "#55efc4")
        else:
            self.add_step({"type": "click_pos", "x": x, "y": y, "clicks": 1, "memo": ""})
            self.set_status(f"좌표 클릭 ({x}, {y}) 추가 — 더블클릭해서 메모를 붙이세요", "#55efc4")

    # ================= 스마트 재생 =================
    def wrap_smart(self, a, b, memo=None):
        """steps[a:b] (녹화된 클릭/키 입력)을 '스마트 재생' 단계 하나로 묶기"""
        items = []
        prev_t = None
        for st in self.steps[a:b]:
            if st["type"] not in ("click", "click_if", "key", "type_text", "sleep", "click_pos"):
                continue
            it = dict(st)
            t = it.pop("t", None)
            it["gap"] = round(t - prev_t, 2) if (t is not None and prev_t is not None) else 2.0
            if t is not None:
                prev_t = t
            items.append(it)
        if not items:
            messagebox.showinfo("알림", "묶을 동작이 없습니다.")
            return
        smart = {"type": "smart", "memo": memo or f"스마트 재생 ({len(items)}개 동작)", "items": items,
                 "window": 6, "fallback_factor": 1.5, "fallback_min": 4.0, "idle_seconds": 120,
                 "after_click": 0.5, "assist": default_assist(), "always": default_always()}
        self.steps[a:b] = [smart]
        self.refresh_list(keep_sel=False)
        self._select([a])

    def wrap_selected_smart(self):
        sel = self.selected_indices()
        if len(sel) < 2 or self.running:
            messagebox.showinfo("알림", "묶을 녹화 단계들을 Shift+클릭으로 범위 선택하세요.")
            return
        if sel != list(range(sel[0], sel[-1] + 1)):
            messagebox.showinfo("알림", "연속된 단계만 묶을 수 있습니다.")
            return
        self.wrap_smart(sel[0], sel[-1] + 1)

    def unwrap_smart(self, idx):
        st = self.steps[idx]
        items = [dict(it) for it in st.get("items", [])]
        for it in items:
            it.pop("gap", None)
        self.steps[idx:idx + 1] = items
        self.refresh_list(keep_sel=False)
        self._select(list(range(idx, idx + len(items))))

    def edit_smart(self, s):
        d = tk.Toplevel(self.root)
        d.title("스마트 재생 설정")
        d.attributes("-topmost", True)
        d.grab_set()
        n_click = sum(1 for it in s["items"] if it["type"] in IMAGE_STEPS)
        ttk.Label(d, text=f"녹화된 동작 {len(s['items'])}개 (그림으로 찾는 클릭 {n_click}개)").grid(
            row=0, column=0, columnspan=2, sticky="w", padx=8, pady=4)
        rows = [("메모", "memo", str),
                ("앞으로 몇 개까지 같이 볼지 (순서가 바뀌어도 따라감)", "window", int),
                ("안 보이면 '녹화 때 걸린 시간 × 이 배수' 기다렸다가 녹화 위치 클릭 (0=안 함)",
                 "fallback_factor", float),
                ("  └ 최소 기다림(초)", "fallback_min", float),
                ("아무것도 진행 안 되면 중단(초)", "idle_seconds", float),
                ("클릭 후 대기(초)", "after_click", float),
                ("다음 동작이 이 시간(초) 안 보이면 도움 규칙 사용", "assist_after", float)]
        s.setdefault("assist_after", (s.get("assist") or {}).get("after", 8.0))
        vs = []
        for k, (lab, key, typ) in enumerate(rows, 1):
            ttk.Label(d, text=lab).grid(row=k, column=0, sticky="w", padx=8, pady=2)
            v = tk.StringVar(value=str(s.get(key, "")))
            ttk.Entry(d, textvariable=v, width=30 if typ is str else 8).grid(row=k, column=1, sticky="w", padx=8)
            vs.append((key, typ, v))

        def ok():
            try:
                for key, typ, v in vs:
                    s[key] = typ(v.get())
            except ValueError:
                messagebox.showerror("오류", "숫자를 확인하세요.", parent=d)
                return
            d.destroy()
            self.refresh_list()

        def assist():
            s.setdefault("assist", default_assist())
            d.destroy()
            self.edit_watch(s["assist"])

        def always():
            s.setdefault("always", default_always())
            d.destroy()
            self.edit_watch(s["always"])

        def unwrap():
            if messagebox.askyesno("풀기", "다시 낱개 단계로 풀까요? (하나씩 고치거나 지울 때)", parent=d):
                d.destroy()
                self.unwrap_smart(self.steps.index(s))
        bf = ttk.Frame(d)
        bf.grid(row=len(rows) + 1, column=0, columnspan=2, pady=6)
        ttk.Button(bf, text="확인", command=ok).pack(side="left", padx=4)
        ttk.Button(bf, text="⚡ 항상 규칙 (보이면 바로)", command=always).pack(side="left", padx=4)
        ttk.Button(bf, text="🛟 막혔을 때 도움 규칙", command=assist).pack(side="left", padx=4)
        ttk.Button(bf, text="낱개로 풀기", command=unwrap).pack(side="left", padx=4)

    @staticmethod
    def _smart_groups(items, templates):
        """같은 자리에서 같은 그림을 여러 번 누른 것 = '반복 동작' (대화 끝내기, [완료] 등)"""
        clicks = [k for k, it in enumerate(items) if it["type"] in IMAGE_STEPS and it.get("pos")]
        group_of = {}
        groups = []
        for k in clicks:
            if k in group_of:
                continue
            g = [k]
            a = items[k]
            ta = templates[a["image"]]
            for j in clicks:
                if j <= k or j in group_of:
                    continue
                b = items[j]
                if abs(a["pos"][0] - b["pos"][0]) > 15 or abs(a["pos"][1] - b["pos"][1]) > 15:
                    continue
                tb = templates[b["image"]]
                if ta.shape != tb.shape:
                    continue
                if cv2.matchTemplate(ta, tb, cv2.TM_CCOEFF_NORMED)[0][0] > 0.9:
                    g.append(j)
                    group_of[j] = len(groups)
            group_of[k] = len(groups)
            groups.append(g)
        common = [g[0] for g in groups if len(g) >= 2]
        repeat = {k for g in groups if len(g) >= 2 for k in g}
        return common, repeat

    def _rule_ok(self, r, now, used, fired_count, fired_names):
        """쿨타임 / 최대 횟수 / '이 규칙 다음에만' 조건 확인"""
        if now - used < r["cooldown"]:
            return False
        if r.get("max_fires", 0) and fired_count >= r["max_fires"]:
            return False
        if r.get("after_rule") and r["after_rule"] not in fired_names:
            return False
        return True

    def _tele_on(self):
        """통장 있는 지저성 마을로 지도 이동 (지저성이동.txt 에 '끔'이라고 쓰면 안 함)"""
        try:
            return open(os.path.join(BASE_DIR, "지저성이동.txt"), encoding="utf-8").read().strip() != "끔"
        except Exception:
            return True

    def _run_smart(self, s, templates):
        self._tele_here = False          # 계정마다: 아직 지저성 마을인지 모름
        """스마트 재생: ① 규칙(보이면 바로) → ② 녹화 동작 → ③ 반복 동작 → ④ 도움 규칙 → ⑤ 녹화 위치 클릭.
        막혀도 멈추지 않고 계속 확인. '끝' 규칙이 실행되거나 최대 시간이 지나면 다음 단계로."""
        items = s.get("items", [])
        window = max(1, int(s.get("window", 6)))
        factor = float(s.get("fallback_factor", 1.5))
        fmin = float(s.get("fallback_min", 4.0))
        idle = float(s.get("idle_seconds", 0))          # 0 = 절대 안 멈춤
        max_sec = float(s.get("max_minutes", 90)) * 60
        after = float(s.get("after_click", 0.5))
        common, repeat = self._smart_groups(items, templates) if items else ([], set())
        stages = [sg for sg in (s.get("stages") or []) if sg.get("name")]
        stage_of = {}
        for sg in stages:
            for m in sg.get("rules", []):
                stage_of.setdefault(m, set()).add(sg["name"])
        stage_cur = {}
        self._stage_mark = None
        quest_tr = {"sig": None, "t": time.perf_counter()}
        town = {"on": False, "t": 0.0}
        common_used = {}
        assist_rules = [r for r in (norm_rule(r) for r in (s.get("assist") or {}).get("rules", []))
                        if rule_ready(r, templates)]
        always_rules = [r for r in (norm_rule(r) for r in (s.get("always") or {}).get("rules", []))
                        if rule_ready(r, templates)]
        used = {}
        fired_count = {}
        sticky = {}
        pend = {}
        confirm_sec = float(s.get("confirm_sec", 0))
        fired_time = {}
        stuck = {"stage": 0, "t": 0.0}
        _dbg = {}                  # 걷기 규칙이 왜 안 움직였는지 한 번씩만 기록
        recent_fires = []          # (시각, 규칙 이름) — 같은 버튼만 계속 누르는지 보기
        kill_burst_rules = [r for r in always_rules if r.get("kill_burst")]
        name_cnt = {}                 # 규칙 이름별 눌린 횟수
        fired_names = set()
        also_block = {}
        tries = {}
        assist_after = float(s.get("assist_after", (s.get("assist") or {}).get("after", 8.0)))
        ptr = 0
        start = last_progress = last_real = time.perf_counter()
        sct = mss.mss()

        def status(msg):
            self.ui(lambda m=msg: self.set_status(m, "#74b9ff"))

        def walk_point(r, pool):
            if r.get("fallback_at"):
                return r["fallback_at"]
            if r.get("fallback_use_walk") and r["when"]:
                for o in pool:
                    if o is not r and o["use_click_at"] and o["click_at"] and o["when"] \
                            and o["when"]["image"] == r["when"]["image"]:
                        return o["click_at"]
            return None
        # ---- 게임 창만 찾기 (기준 그림 = 창 제목 '리니지M') : 빠르고, 뒤에 있는 다른 창과 헷갈리지 않음 ----
        anchor = s.get("roi_anchor", "") or "규_기준_타이틀.png"
        anchor_tpl = templates.get(anchor) if anchor else None
        if anchor_tpl is None and anchor and img_exists(anchor):
            anchor_tpl = imread_gray(img_path(anchor))      # 규칙에 없어도 기준 그림은 읽음
        rb = s.get("roi_box", [-70, -26, 1300, 760])
        roi = {"box": None, "checked": 0.0, "excluded": []}
        excl_tpls = []
        for ex_name in s.get("exclude_titles", ["제외_악몽.png"]):
            if img_exists(ex_name):
                excl_tpls.append(imread_gray(img_path(ex_name)))
        loop_n = 0
        log_path = os.path.join(BASE_DIR, "실행기록.txt")

        def log(msg):
            try:
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + msg + "\n")
            except Exception:
                pass

        all_always = (s.get("always") or {}).get("rules", [])
        skipped = [r.get("memo", "") for r in all_always if not rule_ready(norm_rule(r), templates)]
        log(f"===== 스마트 재생 시작: 규칙 {len(always_rules)}개 사용 / 그림 없어서 건너뜀 {len(skipped)}개"
            f" (그림 폴더: {IMG_DIR})")
        for m in skipped:
            log(f"   건너뜀(그림 없음): {m}")
        if skipped:
            status(f"⚠ 그림이 없는 규칙 {len(skipped)}개 건너뜀 — images 폴더 확인 (실행기록.txt)")

        def grab_frame():
            t = time.perf_counter()
            if anchor_tpl is not None and (roi["box"] is None or t - roi["checked"] > 4):
                mon = sct.monitors[0]
                full = cv2.cvtColor(np.array(sct.grab(mon)), cv2.COLOR_BGRA2GRAY)
                r_ = cv2.matchTemplate(full, anchor_tpl, cv2.TM_CCOEFF_NORMED)
                roi["checked"] = t
                ah, aw = anchor_tpl.shape[:2]
                cands = []                       # 리니지 창이 여러 개면 후보 여러 개
                excluded = []                    # 본캐 창 (제목에 '악몽' 등) → 건드리지 않음
                for _ in range(8):
                    _, mv_, _, lc = cv2.minMaxLoc(r_)
                    if mv_ < 0.85:
                        break
                    c_ = (mon["left"] + lc[0] + aw // 2, mon["top"] + lc[1] + ah // 2)
                    r_[max(0, lc[1] - ah):lc[1] + ah, max(0, lc[0] - aw):lc[0] + aw] = -1
                    is_ex = False
                    for ex_tpl in excl_tpls:
                        fx, fy = lc[0] + aw // 2, lc[1] + ah // 2
                        sub = full[max(0, fy - 14):fy + 14, max(0, fx + 30):fx + 140]
                        if sub.shape[0] >= ex_tpl.shape[0] and sub.shape[1] >= ex_tpl.shape[1] and \
                                cv2.minMaxLoc(cv2.matchTemplate(sub, ex_tpl, cv2.TM_CCOEFF_NORMED))[1] >= 0.8:
                            is_ex = True
                    if is_ex:
                        excluded.append(c_)
                    else:
                        cands.append(c_)
                roi["excluded"] = excluded
                pick = None
                # ⓪ 모니터 가운데 큰 게임 창(새 계정 창)이 있으면 → 그 창 것만 (작게 줄인 본캐·ewfw 창 제외)
                nrc = self._new_client_rect()
                if not nrc and sys.platform == "win32" and getattr(self, "_client_hwnd", None):
                    # 이번 계정 게임 창이 닫힘(거래 끝나고 종료 등) → 다른 창(ewfw·본캐)으로 옮겨가지 않고 이 단계 끝
                    if not self._client_alive():
                        log("이번 계정 게임 창이 닫힘 → 이 단계 끝 (ewfw·본캐 창은 안 건드림)")
                        return True
                if nrc:
                    ins0 = [c for c in cands if nrc[0] - 5 <= c[0] <= nrc[2] and nrc[1] - 5 <= c[1] <= nrc[1] + 60]
                    if ins0:
                        cands = ins0
                    else:
                        # 제목 글자를 못 찾아도 창 위치로 기준점 계산 (제목 '리니지M' 글자 = 창 왼쪽 위 + (66, 19))
                        cands = [(nrc[0] + 66, nrc[1] + 19)]
                mv = 1.0 if cands else 0.0
                if len(cands) > 1:
                    def inside(c, L, T, R2, B2):
                        return L <= c[0] <= R2 and T <= c[1] <= B2
                    # ① 지금 앞에 떠 있는(활성) 창 안의 것
                    fg = foreground_rect()
                    if fg:
                        ins = [c for c in cands if inside(c, *fg)]
                        if len(ins) == 1:
                            pick = ins[0]
                    # ② 방금까지 쓰던 창과 가장 가까운 것
                    if pick is None and roi.get("anchor"):
                        ax_, ay_ = roi["anchor"]
                        pick = min(cands, key=lambda c: (c[0] - ax_) ** 2 + (c[1] - ay_) ** 2)
                    # ③ 마우스가 올라가 있는 창
                    if pick is None:
                        mx, my = self.ms.position
                        ins = [c for c in cands if inside((mx, my), c[0] + rb[0], c[1] + rb[1],
                                                          c[0] + rb[2], c[1] + rb[3])]
                        if ins:
                            pick = ins[0]
                elif cands:
                    pick = cands[0]
                if pick is None and cands:
                    pick = cands[0]
                if pick is not None:
                    roi["anchor"] = pick
                    cx, cy = pick
                    L = max(mon["left"], cx + rb[0])
                    T = max(mon["top"], cy + rb[1])
                    R_ = min(mon["left"] + mon["width"], cx + rb[2])
                    B_ = min(mon["top"] + mon["height"], cy + rb[3])
                    new_box = {"left": int(L), "top": int(T), "width": int(R_ - L), "height": int(B_ - T)}
                    if new_box != roi["box"]:
                        log(f"게임 창 찾음: {new_box}")
                    roi["box"] = new_box
                else:
                    if roi["box"] is not None:
                        log("게임 창 기준 그림을 못 찾음 → 화면 전체에서 찾기")
                    roi["box"] = None
            box = roi["box"] or sct.monitors[0]
            raw_ = np.array(sct.grab(box))
            extra = {"raw": raw_, "scene_org": None}
            if roi["box"] and roi.get("anchor"):
                ax_, ay_ = roi["anchor"]
                # 장면 사진(게임 영역) 왼쪽 위 = 기준점 중심 - (60, 16)
                extra["scene_org"] = (ax_ - 60 - box["left"], ay_ - 16 - box["top"])

            def getB():
                mon = sct.monitors[0]
                rawb = np.array(sct.grab(mon))
                boxes = [roi["box"]] if roi["box"] else []
                for ex in roi.get("excluded", []):      # 본캐 창도 가림
                    boxes.append({"left": ex[0] + rb[0], "top": ex[1] + rb[1],
                                  "width": rb[2] - rb[0], "height": rb[3] - rb[1]})
                for b in boxes:
                    xa, ya = b["left"] - mon["left"], b["top"] - mon["top"]
                    rawb[max(0, ya):max(0, ya + b["height"]), max(0, xa):max(0, xa + b["width"])] = 0
                # 받는 캐릭터 창(다른 리니지M 창) 안만 남기고 나머지(유튜브·바탕화면 등)는 가림
                brs = self._b_window_rects()
                if brs:
                    keep = np.zeros(rawb.shape[:2], bool)
                    for (l_, t_, r_, b_) in brs:
                        keep[max(0, t_ - mon["top"]):max(0, b_ - mon["top"]),
                             max(0, l_ - mon["left"]):max(0, r_ - mon["left"])] = True
                    rawb[~keep] = 0
                    # 받는 창 부분만 잘라서 찾음 (모니터 전체보다 훨씬 빠름 → 거래 버튼 빨리 누름)
                    x0 = max(0, min(r[0] for r in brs) - mon["left"] - 2)
                    y0 = max(0, min(r[1] for r in brs) - mon["top"] - 2)
                    x1 = min(rawb.shape[1], max(r[2] for r in brs) - mon["left"] + 2)
                    y1 = min(rawb.shape[0], max(r[3] for r in brs) - mon["top"] + 2)
                    if x1 - x0 > 50 and y1 - y0 > 50:
                        rawc = np.ascontiguousarray(rawb[y0:y1, x0:x1])
                        return (cv2.cvtColor(rawc, cv2.COLOR_BGRA2GRAY), mon["left"] + x0, mon["top"] + y0, {"raw": rawc})
                return (cv2.cvtColor(rawb, cv2.COLOR_BGRA2GRAY), mon["left"], mon["top"], {"raw": rawb})
            extra["getB"] = getB
            return (cv2.cvtColor(raw_, cv2.COLOR_BGRA2GRAY), box["left"], box["top"], extra)

        _rc = self._new_client_rect()
        if _rc and _rc[2] - _rc[0] >= 1000:
            # 창이 아직 큼 = 해상도가 안 바뀜 → 여기서 직접 1280x720으로 바꿔봄
            log(f"게임 창이 큼 (가로 {_rc[2] - _rc[0]}) → 해상도 800x450으로 바꾸기 시도")
            self._ensure_1280(log)
        if self._close_res_panel():
            log("해상도 설정판이 열려 있어서 [취소]로 닫음")
        self._activate_new_client()
        _rc = self._new_client_rect()
        if _rc and _rc[2] - _rc[0] >= 1000:
            log(f"⛔ 게임 창이 800x450보다 큼 (가로 {_rc[2] - _rc[0]}) → 해상도가 안 바뀜 · 이 계정은 그만")
            return f"게임 창이 800x450보다 큼 (가로 {_rc[2] - _rc[0]}px) — 해상도 변경 실패"
        if float(s.get("start_delay", 0)) > 0:
            status(f"⏳ {s['start_delay']}초 기다린 뒤 시작 (화면 안정)")
            self._wait(float(s["start_delay"]))
        resfix = {"t": 0.0, "n": 0, "w": None, "x": 0}     # 게임 창 크기 바뀜 감시
        try:
            while not self.stop_flag.is_set():
                if self._corner():
                    return True
                now = time.perf_counter()
                if now - start > max_sec:
                    return True
                frame = grab_frame()
                if frame is True:        # 이번 계정 게임 창이 닫힘 → 이 단계 끝
                    return True
                cache = {}
                # ---- 게임 들어간 뒤 창 크기가 바뀜(계정에 저장된 해상도가 늦게 적용됨) → 800x450으로 다시 + 왼쪽 아래로
                if now - resfix["t"] > 2.0 and resfix["n"] < 2:
                    resfix["t"] = now
                    _rcz = self._new_client_rect()
                    if _rcz:
                        _wz = _rcz[2] - _rcz[0]
                        if resfix["w"] is None:
                            resfix["w"] = _wz
                        elif abs(_wz - resfix["w"]) > 40 or abs(_rcz[0] - resfix["x"]) > 60:
                            resfix["n"] += 1
                            log(f"🖥 게임 창 크기·자리가 바뀜 (가로 {resfix['w']}→{_wz}) → 해상도 800x450으로 다시 맞추고 왼쪽 아래로")
                            self._ensure_1280(log)
                            self._close_res_panel()
                            self._place_new_client(log)
                            _rcz = self._new_client_rect() or _rcz
                            resfix["w"] = _rcz[2] - _rcz[0]
                            roi["box"] = None
                            roi["anchor"] = None
                            last_progress = time.perf_counter()
                        resfix["x"] = _rcz[0]
                # ---- 막힘 대처: 1분 동안 아무 규칙도 안 눌림 → 기록 저장 → ESC → [메인] → 가운데 → 게임 끄고 다음 계정
                last_any = max(fired_time.values(), default=start)
                if stuck["stage"] and last_any > stuck["t"]:
                    log("✅ 막힘 풀림 → 평소대로 진행")
                    stuck["stage"] = 0
                # ---- 같은 버튼(1~2개)만 2분 넘게 계속 누름 = 게임이 안 넘어감 (게임 자체 버그 등) → 게임 끄고 다음 계정
                #      (이 계정은 맨 뒤에서 한 번 더 → 또 그러면 오늘은 건너뜀)
                if getattr(self, "_srv_flag", False):
                    return "server_down"
                force_kill = False
                if recent_fires:
                    recent_fires[:] = [x for x in recent_fires if now - x[0] <= 150]
                    if len(recent_fires) >= 30 and recent_fires and now - recent_fires[0][0] >= 120 \
                            and len({m for _, m in recent_fires}) <= 2:
                        names = " / ".join(sorted({m for _, m in recent_fires}))
                        log(f"⛔ 같은 버튼만 2분 넘게 반복 ({names}) → 게임 끄고 다음 계정")
                        recent_fires.clear()
                        force_kill = True
                if not force_kill and recent_fires:
                    # 게임이 꼬여서 같은 안내만 계속 뜨는 규칙 (예: 소지품이 열려 있는데 '소지품 버튼을 눌러주세요')
                    for _kr in kill_burst_rules:
                        _kn, _ks = _kr["kill_burst"]
                        if sum(1 for _t, _m in recent_fires if _m == _kr["memo"] and now - _t <= _ks) >= _kn:
                            log(f"⛔ '{_kr['memo']}' {_ks}초 안에 {_kn}번 → 게임이 꼬임 → 게임 끄고 다음 계정")
                            recent_fires.clear()
                            force_kill = True
                            break
                if not s.get("no_stuck_guard") or force_kill:
                    gl, gt, so = frame[1], frame[2], frame[3].get("scene_org")
                    def scr(sx, sy):
                        if so is None:
                            return None
                        return int(gl + so[0] + sx), int(gt + so[1] + sy)
                    since = now - (stuck["t"] if stuck["stage"] else last_any)
                    if stuck["stage"] == 0 and since > 60 and not force_kill:
                        self._save_stuck(frame, s.get("memo", ""), log_path)
                        if self._server_lost_check("(1분 막힘)"):
                            self._srv_flag = True
                            return "server_down"
                        log("⛔ 1분 동안 아무것도 못 누름 → 막힘 기록 저장 · ESC 눌러봄")
                        self._tap(keyboard.Key.esc)
                        stuck.update(stage=1, t=now)
                        continue
                    if stuck["stage"] == 1 and since > 10 and not force_kill:
                        mt = imread_gray(img_path("규_메인.png")) if img_exists("규_메인.png") else None
                        hit = None
                        if mt is not None and mt.shape[0] <= frame[0].shape[0] and mt.shape[1] <= frame[0].shape[1]:
                            _r = cv2.matchTemplate(frame[0], mt, cv2.TM_CCOEFF_NORMED)
                            _, _mv, _, _ml = cv2.minMaxLoc(_r)
                            if _mv >= 0.85:
                                hit = (gl + _ml[0] + mt.shape[1] // 2 + 37, gt + _ml[1] + mt.shape[0] // 2)
                        if hit:
                            log("⛔ 막힘 → 좌측 [메인] 퀘스트 클릭")
                            self._click(*hit, 1)
                        stuck.update(stage=2, t=now)
                        continue
                    if stuck["stage"] == 2 and since > 10 and not force_kill:
                        c = scr(408, 257)          # 게임 화면 가운데 (800x450 창 기준)
                        if c:
                            log("⛔ 막힘 → 게임 화면 가운데 클릭")
                            self._click(*c, 1)
                        stuck.update(stage=3, t=now)
                        continue
                    if force_kill or (stuck["stage"] == 3 and since > 20):
                        if self._server_lost_check("(2분 막힘)"):
                            self._srv_flag = True
                            return "server_down"
                        if not force_kill:
                            log("⛔ 2분 넘게 막힘 → 게임 끄고 다음 계정")
                        _fr = grab_frame()
                        if _fr is True:
                            return True
                        self._save_stuck(_fr, s.get("memo", "") + "_끄기직전", log_path)
                        c = scr(784, 15)           # 제목줄 X (800x450 창 기준)
                        if c:
                            self._click(*c, 1)
                        q = imread_gray(img_path("마_게임종료문구.png")) if img_exists("마_게임종료문구.png") else None
                        end_ = time.perf_counter() + 8
                        while q is not None and time.perf_counter() < end_ and not self.stop_flag.is_set():
                            qx, qy, _q = find_on_screen(q, 0.85)
                            if qx is not None:
                                self._wait(0.4)
                                self._click(qx + 88, qy + 80, 1)
                                break
                            time.sleep(0.3)
                        self._wait(5.0)
                        return "stuck_next"
                loop_n += 1
                if loop_n % 50 == 1:
                    log(f"화면 확인 {loop_n}회째 · 1회 {int((time.perf_counter() - now) * 1000)}ms · "
                        f"찾는 범위 {'게임 창만' if roi['box'] else '화면 전체'}")

                def seen(sp):
                    key = (sp["image"], tuple(sp["pos"]) if sp.get("pos") else None, sp.get("radius", 0),
                           sp.get("threshold", 0.8), bool(sp.get("color")), sp.get("tint", ""), bool(sp.get("blue_text")),
                           sp.get("win", ""), tuple(sp.get("area") or ()), sp.get("min_bright", 0),
                           tuple(sp.get("red_area") or ()), tuple(sp.get("scales") or ()),
                           str(sp.get("mask") or ""))
                    if key not in cache:
                        if sp["image"] not in templates:      # 규칙 목록에 없던 그림(같이 보여야 하는 그림 등)
                            templates[sp["image"]] = imread_gray(img_path(sp["image"])) if img_exists(sp["image"]) else None
                        if templates[sp["image"]] is None:
                            cache[key] = None
                            return None
                        cache[key] = self._match(sp, templates[sp["image"]], frame)
                    return cache[key]

                def in_town():
                    # 은기사 마을 글자(미니맵 아래)가 한 번이라도 보였으면 이 단계 동안은 마을로 봄
                    if not town["on"] and time.perf_counter() - town["t"] > 0.8:
                        town["t"] = time.perf_counter()
                        for _n, _sc in (("규_은기사마을위치.png", None), ("규_은기사마을위치2.png", [1.0, 0.985, 1.015, 0.97]),
                                        ("규_은기사마을도착.png", None), ("지_지저성마을지역.png", None)):
                            if img_exists(_n):
                                _sp = {"image": _n, "threshold": 0.72 if _n.startswith("지_") else 0.85,
                                       "offset_x": 0, "offset_y": 0}
                                if _sc:
                                    _sp["scales"] = _sc
                                try:
                                    if seen(_sp) is not None:
                                        town["on"] = True
                                        log(f"🏘 마을 확인({_n[:-4]}) → AUTO·퀘스트 줄은 안 건드림")
                                        break
                                except Exception:
                                    pass
                    return town["on"]

                def fire_rules(rules_, label):
                    for r in rules_:
                        rid = id(r)
                        _m = r["memo"]
                        if ("AUTO" in _m or "퀘스트 첫 줄" in _m or "스킬 2초" in _m or "새 스킬" in _m) and in_town():
                            continue        # 은기사 마을에서는 AUTO·퀘스트 줄·스킬 규칙 안 씀
                        if stage_of.get(r["memo"]) and stage_cur.get("name") not in stage_of[r["memo"]]:
                            continue        # 진행도: 지금 퀘스트 단계의 규칙이 아님
                        if not self._rule_ok(r, now, used.get(rid, 0), fired_count.get(rid, 0), fired_names):
                            continue
                        if r.get("teleport") and not self._tele_on():
                            continue        # 지저성 마을로 이동 꺼짐
                        if r.get("teleport") and getattr(self, "_tele_here", False):
                            continue        # 이미 지저성 마을에 있음 (지도에서 확인함) → 지도 이동 안 함
                        if r.get("need") and self._tele_on() and not getattr(self, "_tele_here", False) \
                                and seen(r["need"]) is None:
                            continue        # 통장 있는 마을(지저성)에 도착해야 통장 찾기 시작
                        if r.get("pause_need") and not sticky.get("need") and seen(r["pause_need"]) is not None:
                            sticky["need"] = True     # 한 번이라도 보였을 때만 쉬기 적용
                        if r.get("pause_if") and (sticky.get("need") or not r.get("pause_need")) \
                                and time.perf_counter() - start < float(r.get("pause_max", 60)) \
                                and any(seen(x) is not None for x in
                                        (r["pause_if"] if isinstance(r["pause_if"], list) else [r["pause_if"]])):
                            continue        # 먼저 할 일(다이아) 끝날 때까지 잠깐 쉼
                        if r.get("also") and seen(r["also"]) is None:
                            if r.get("also_grace"):
                                # 같이 보여야 하는 그림이 계속 안 보이면 N초 뒤엔 그냥 진행 (그림이 안 맞아서 영영 멈추는 것 방지)
                                # 단, 방금(12초 안) 받는 캐릭터를 직접 눌렀을 때만 — 아니면 엉뚱한 캐릭터가 선택된 것
                                _ab = also_block.setdefault(rid, time.perf_counter())
                                _lc = max([fired_time.get(_n, -1e9) for _n in fired_time if "캐릭터 클릭" in _n] or [-1e9])
                                if time.perf_counter() - _ab < float(r["also_grace"]) \
                                        or time.perf_counter() - _lc > 12:
                                    continue
                            else:
                                continue        # 같이 보여야 하는 그림
                        else:
                            also_block.pop(rid, None)
                        if r.get("before_rule") and r["before_rule"] in fired_names:
                            continue        # 그 규칙이 한 번이라도 됐으면 더 안 함
                        if r.get("lap_only") and not LAPTOP:
                            continue        # 노트북용에서만 쓰는 규칙
                        if r.get("lap_off"):
                            continue        # 노트북에서는 안 쓰는 규칙 (ewfw 글자로 찾는 것)
                        if r.get("pc_only") and LAPTOP:
                            continue        # 데스크탑에서만 쓰는 규칙
                        if r.get("quiet_after") and any(
                                time.perf_counter() - fired_time.get(_qn, -1e9) < float(_qs)
                                for _qn, _qs in r["quiet_after"]):
                            continue        # 그 규칙(예: 그림리퍼 찾아 걷기) 직후 몇 초 동안은 안 함
                        if r.get("idle_after") and \
                                time.perf_counter() - max(fired_time.values(), default=start) < float(r["idle_after"]):
                            continue        # 한동안 아무것도 안 눌렸을 때만 (막힘 풀기)
                        if r.get("shared_cd") and \
                                time.perf_counter() - fired_time.get(r["memo"], -1e9) < float(r.get("cooldown", 0)):
                            continue        # 같은 이름 규칙(그림만 다른 것)끼리 쿨타임 같이 씀
                        if r.get("need_count") and \
                                name_cnt.get(r["need_count"][0], 0) < int(r["need_count"][1]):
                            continue    # 그 규칙이 n번 눌린 뒤에만 (예: 30000 다이아 4개 다 쓴 뒤 소지품 닫기)
                        if r.get("skip_count") and \
                                name_cnt.get(r["skip_count"][0], 0) >= int(r["skip_count"][1]):
                            continue    # 그 규칙이 n번 눌렸으면 이제 안 함 (예: 다이아 4개 다 씀)
                        if r.get("after_order"):
                            _oa, _ob = r["after_order"][:2]
                            if _oa not in fired_time or fired_time.get(_ob, 0) <= fired_time.get(_oa, 0):
                                continue    # 순서: _oa 다음에 _ob 가 다시 눌려야 (예: 상자 확인이 아니라 다이아 확인 뒤에 잠금)
                        if r.get("after_gap") and r.get("after_rule") and \
                                time.perf_counter() - fired_time.get(r["after_rule"], 0) < float(r["after_gap"]):
                            continue        # 앞 규칙 직후 잠깐 기다림
                        p = seen(r["when"]) if r["when"] else None
                        if r["when"] and p is None:
                            continue
                        _ul = r["unless"]
                        if (r.get("unless_off_after") and any(n in fired_names for n in r["unless_off_after"])) or \
                                (r.get("unless_off_gap") and r["unless_off_gap"][0] in fired_time and
                                 time.perf_counter() - fired_time[r["unless_off_gap"][0]] > float(r["unless_off_gap"][1])):
                            # 못 올리는 상자를 건너뛰기로 함 → 상자 그림 때문에 막히던 건 무시
                            _ul = [u for u in _ul if not str(u.get("image", "")).startswith("마_Choice")]
                        for _di, _dn, _ds in (r.get("unless_drop") or []):
                            # 거래 물품(주문서 등): 그 물품 규칙을 누르고 n초 지났으면 (못 올리는 물품) 그 그림 때문에 막히지 않음
                            if _dn in fired_time and time.perf_counter() - fired_time[_dn] > float(_ds):
                                _ul = [u for u in _ul if u.get("image") != _di]
                        _blk = next((u for u in _ul if seen(u) is not None), None)
                        if _blk is not None:
                            if r.get("toward") and not _dbg.get(("u", r["memo"], _blk.get("image"))):
                                _dbg[("u", r["memo"], _blk.get("image"))] = 1
                                log(f"… (걷기 안 함: {_blk.get('image')} 보임)")
                            continue
                        if r["use_click_at"] and r["click_at"]:
                            # 직접 찍어 둔 좌표가 있으면 그게 우선
                            if r["target"] and seen(r["target"]) is None and \
                                    r["target"].get("image") != anchor:
                                continue
                            cx, cy = r["click_at"]
                        elif r["target"]:
                            t2 = seen(r["target"])
                            if t2 is None:
                                if r.get("toward") and not _dbg.get(("t", r["memo"])):
                                    _dbg[("t", r["memo"])] = 1
                                    log("… (걷기 안 함: 기준 그림 " + str(r["target"].get("image")) + " 못 찾음)")
                                continue
                            cx, cy = t2[0] + r["target"]["offset_x"], t2[1] + r["target"]["offset_y"]
                            _cir = r.get("circle")
                            if _cir:
                                # 받는 캐릭터가 안 보일 때: 내 캐릭터 둘레를 한 칸씩 빙글빙글 (멀리 안 감)
                                import math as _m
                                _n = max(3, int(_cir.get("n", 8)))
                                _k = fired_count.get(rid, 0) % _n
                                _a = 2 * _m.pi * _k / _n - _m.pi / 2
                                cx = int(cx + float(_cir.get("r", 35)) * _m.cos(_a))
                                cy = int(cy + float(_cir.get("r", 35)) * _m.sin(_a))
                            _tw = r.get("toward")
                            if _tw and roi.get("anchor"):
                                # 목표(예: 받는 캐릭터 자리)가 안 보일 때 → 내 캐릭터(화면 가운데)에서 그쪽으로 한 칸만 걷기
                                _ax, _ay = roi["anchor"]
                                _ccx, _ccy = _ax + _tw["center"][0], _ay + _tw["center"][1]
                                _dx, _dy = cx - _ccx, cy - _ccy
                                _d = (_dx * _dx + _dy * _dy) ** 0.5
                                if _d < float(_tw.get("near", 60)):
                                    if not _dbg.get(("n", r["memo"])):
                                        _dbg[("n", r["memo"])] = 1
                                        log("… (걷기 안 함: 받는 캐릭터 자리가 내 캐릭터 바로 옆)")
                                    continue
                                _st = float(_tw.get("step", 100))
                                _av = _tw.get("avoid")          # 누르면 안 되는 곳(NPC 몸) 근처면 더 멀리 찍음
                                for _k in range(3):
                                    _s = min(_d, _st) / _d
                                    cx, cy = int(_ccx + _dx * _s), int(_ccy + _dy * _s)
                                    if not _av or ((cx - t2[0] - _av[0]) ** 2 + (cy - t2[1] - _av[1]) ** 2) ** 0.5 > _av[2]:
                                        break
                                    _st += 60
                        elif r.get("hold_key"):
                            cx = cy = None
                        elif p is not None:
                            cx, cy = p[0] + r["when"]["offset_x"], p[1] + r["when"]["offset_y"]
                        else:
                            continue
                        if cx is not None and not any(isinstance(r.get(_k), dict) and r[_k].get("win") == "B"
                                                      for _k in ("when", "target")):
                            # 게임 창 밖(바탕화면·작업표시줄·다른 창)은 절대 안 누름 (받는 창 B 규칙은 빼고)
                            try:
                                _gl, _gt = frame[1], frame[2]
                                _gh, _gw = frame[0].shape[:2]
                                if not (_gl <= cx < _gl + _gw and _gt <= cy < _gt + _gh):
                                    if not _dbg.get(("out", r["memo"])):
                                        _dbg[("out", r["memo"])] = 1
                                        log(f"… ({r['memo']}: 누를 자리가 게임 창 밖 ({int(cx)},{int(cy)}) → 안 누름)")
                                    continue
                            except Exception:
                                pass
                        if r.get("auto_off_check") and cx is not None and self._auto_on_sure(cx, cy):
                            continue        # AUTO가 이미 켜져 있음(주황색) → 누르면 꺼지니까 안 누름
                        if cx is not None and roi.get("anchor") and not r.get("allow_arrow"):
                            _ax, _ay = roi["anchor"]
                            _az = lap_info().get("arrow", [112, 140, 100, 126]) if LAPTOP else [112, 140, 100, 126]
                            if _az[0] <= cx - _ax <= _az[1] and _az[2] <= cy - _ay <= _az[3]:
                                continue    # 퀘스트창 접기 화살표(<) 자리는 절대 안 누름
                        if r.get("need_auto_on") and roi.get("anchor"):
                            _ax, _ay = roi["anchor"]
                            _ao = lap_info().get("fixed", {}).get("604,367", [604, 367]) if LAPTOP else [604, 367]
                            if not self._auto_is_on(_ax + _ao[0], _ay + _ao[1]):
                                continue    # AUTO가 꺼져 있으면 스킬 안 누름
                        if r.get("skip_if_auto_on") and roi.get("anchor"):
                            _ax, _ay = roi["anchor"]
                            _ao = lap_info().get("fixed", {}).get("604,367", [604, 367]) if LAPTOP else [604, 367]
                            if self._auto_on_sure(_ax + _ao[0], _ay + _ao[1]):
                                # AUTO 켜져 있음(사냥 중) → 퀘스트 줄 눌러서 이동하면 AUTO가 풀리니까 안 누름
                                # 단, 처치 숫자(퀘스트 줄)가 오래 안 바뀌면(잡을 몬스터가 없음) → 그때는 다시 눌러서 이동
                                if not (r.get("stale_sec") and time.perf_counter() - quest_tr["t"] >= float(r["stale_sec"])):
                                    continue
                                quest_tr["t"] = time.perf_counter()
                        if r.get("auto_on_check") and cx is not None and not self._auto_is_on(cx, cy):
                            continue        # AUTO가 꺼져 있음 → 끌 필요 없음
                        if r.get("blue_px") and p is not None:
                            # 찾은 그림 옆 아이콘이 파란색(켜진 탭)일 때만
                            bx0, by0, bx1, by1, bmin = r["blue_px"]
                            try:
                                with mss.mss() as _sc:
                                    _im = np.array(_sc.grab({"left": int(p[0] + bx0), "top": int(p[1] + by0),
                                                             "width": int(bx1 - bx0), "height": int(by1 - by0)}))
                                _r = _im[..., :3].astype(np.int32)
                                if int(((_r[..., 0] > 150) & (_r[..., 0] - _r[..., 2] > 60)).sum()) < bmin:
                                    continue
                            except Exception:
                                continue
                        if r.get("gold_px_max") and p is not None:
                            # 퀘스트 탭 아이콘이 금색(켜짐)이면 → 이미 퀘스트 탭이라 안 누름
                            gx0, gy0, gx1, gy1, gmax = r["gold_px_max"]
                            try:
                                with mss.mss() as _sc:
                                    _im = np.array(_sc.grab({"left": int(p[0] + gx0), "top": int(p[1] + gy0),
                                                             "width": int(gx1 - gx0), "height": int(gy1 - gy0)}))
                                _r = _im[..., :3].astype(np.int32)
                                B_, G_, R_ = _r[..., 0], _r[..., 1], _r[..., 2]
                                if int(((R_ > 170) & (G_ > 120) & (B_ < 110) & (R_ - B_ > 80)).sum()) > gmax:
                                    continue
                            except Exception:
                                continue
                        # 여러 번 눌러도 진행 안 되면 → 조금 이동 후 다시
                        wp = walk_point(r, rules_) if r.get("max_tries", 0) > 0 else None
                        if wp and tries.get(rid, 0) >= r["max_tries"]:
                            for _ in range(int(r.get("fallback_times", 2))):
                                self._click(int(wp[0]), int(wp[1]), 1)
                                self._wait(0.8)
                            tries[rid] = 0
                            used[rid] = time.perf_counter()
                            return "fired"
                        for k in list(tries):
                            if k != rid:
                                tries[k] = 0
                        tries[rid] = tries.get(rid, 0) + 1
                        if confirm_sec > 0 and not r.get("no_confirm"):
                            # 화면 버벅임 대비: 같은 상황이 잠깐(기본 0.35초) 계속 보일 때만 누름
                            pv = pend.get(rid)
                            if pv is None or pv[1] < loop_n - 1:
                                pend[rid] = (time.perf_counter(), loop_n)
                                continue
                            pend[rid] = (pv[0], loop_n)
                            if time.perf_counter() - pv[0] < confirm_sec:
                                continue
                            pend.pop(rid, None)
                        if r.get("noclick"):
                            cx = cy = None
                        if r.get("pre_delay") and cx is not None:
                            self._wait(float(r["pre_delay"]))      # 화면이 안정될 때까지 잠깐 기다렸다가 누름
                        if cx is not None and r.get("scroll"):
                            # 마우스를 그 자리에 두고 휠 굴리기 (+ 위로 / - 아래로)
                            self.ms.position = (int(cx), int(cy))
                            self._wait(0.15)
                            for _ in range(abs(int(r["scroll"]))):
                                self.ms.scroll(0, 1 if r["scroll"] > 0 else -1)
                                self._wait(0.05)
                        elif cx is not None and r.get("click_gap") and r["clicks"] > 1:
                            for _k in range(r["clicks"]):          # 한 번씩 간격 두고 (선택 → 사용)
                                self._click(int(cx), int(cy), 1)
                                self._wait(float(r["click_gap"]))
                        elif cx is not None:
                            _tg = r.get("target") or {}
                            if sys.platform == "win32" and _tg.get("image") == "규_기준_타이틀.png" \
                                    and int(_tg.get("offset_x", 0)) >= 700 and self._is_receiver_hwnd(self._root_at(cx, cy)):
                                # 게임 끄기 X 를 누르려는데 그 자리가 통장(ewfw) 창 → 절대 안 누름
                                if not _dbg.get(("recvX", r["memo"])):
                                    _dbg[("recvX", r["memo"])] = 1
                                    log(f"🛡 '{r['memo']}' — 누를 X가 통장 창 위 → 안 누름")
                                continue
                            self._click(int(cx), int(cy), r["clicks"])
                        if r.get("hold_key"):
                            keys = parse_key_combo(r["hold_key"])
                            for k in keys:
                                self.kb.press(k)
                            self._wait(float(r.get("hold_sec", 1.0)))
                            for k in reversed(keys):
                                self.kb.release(k)
                        used[rid] = time.perf_counter()
                        if r.get("tele_here"):
                            self._tele_here = True      # 지도에 '지저성 마을'이 떠 있음 = 이미 여기 → 이동 안 함
                        fired_count[rid] = fired_count.get(rid, 0) + 1
                        fired_names.add(r["memo"])
                        name_cnt[r["memo"]] = name_cnt.get(r["memo"], 0) + 1
                        for _mk in r.get("marks", []) or []:
                            fired_names.add(_mk)          # 이 규칙이 실행되면 다른 규칙도 '실행됨'으로 침
                        if "출석 보상 창" in r["memo"]:
                            _acc = getattr(self, "last_acc", None) or {}
                            if _acc and not _acc.get("_attended"):
                                _acc["_attended"] = True
                                acc_update(_acc.get("id", ""), attend=True)     # accounts.csv 오늘 칸 → Y
                        fired_time[r["memo"]] = time.perf_counter()
                        recent_fires.append((fired_time[r["memo"]], r["memo"]))
                        self._auto_shot(frame[3].get("raw"), r["memo"])     # 누르기 직전 화면 자동 저장
                        status(f"▶ {label}: {r['memo']}  ({min(ptr + 1, len(items))}/{len(items)})  (F8 정지)")
                        _memo_show = r['memo']
                        if LAPTOP and lap_info().get("recv", {}).get("name"):
                            _memo_show = _memo_show.replace("ewfw", lap_info()["recv"]["name"])   # 노트북: 받는 캐릭터 이름으로 보이게
                        log(f"▶ {_memo_show}  클릭 ({cx}, {cy})")
                        if r.get("finish"):
                            return "finish"
                        self._wait(after)
                        return "fired"
                    return None

                if roi.get("anchor") and not in_town():
                    try:
                        _ax, _ay = roi["anchor"]
                        _ao = lap_info().get("fixed", {}).get("604,367", [604, 367]) if LAPTOP else [604, 367]
                        self._auto_track((_ax + _ao[0], _ay + _ao[1]))
                    except Exception:
                        pass
                # ① 규칙: 보이면 바로 (튜토리얼 안내, 팝업, 스탯창, 대화 끝내기 …)
                # 퀘스트 첫 줄(처치 숫자) 변화 감시: 바뀌면 시간 갱신
                try:
                    _so = frame[3].get("scene_org")
                    if _so is not None:
                        _g = frame[0][max(0, _so[1] + 158):max(0, _so[1] + 182), max(0, _so[0] + 5):max(0, _so[0] + 180)]
                        _sig = (_g > 170) if _g.size else None      # 흰 글자만 (뒤 배경 움직임은 무시)
                        if _sig is not None:
                            if quest_tr.get("sig") is None or quest_tr["sig"].shape != _sig.shape or \
                                    float((_sig != quest_tr["sig"]).mean()) > 0.01:
                                quest_tr["t"] = time.perf_counter()
                            quest_tr["sig"] = _sig
                except Exception:
                    pass
                if stages:
                    # 진행도: 왼쪽 퀘스트창의 표시로 지금 단계를 정함 (안 보이면 직전 단계 유지)
                    hit = None
                    for sg in stages:
                        if any(seen(m) is not None for m in sg.get("markers", [])):
                            hit = sg
                            break
                    if hit is None and s.get("stage_default") and stage_cur.get("name") != s["stage_default"]["name"] \
                            and seen(s["stage_default"]["marker"]) is not None:
                        hit = s["stage_default"]       # 퀘스트창은 보이는데 아는 퀘스트가 아님 → 기타
                    if hit is not None and hit["name"] != stage_cur.get("name"):
                        stage_cur["name"] = hit["name"]
                        stage_cur["no"] = stages.index(hit) + 1 if hit in stages else 0
                        _tot = len([x for x in stages if x.get("markers")])
                        _no = f"{stage_cur['no']}/{_tot}" if stage_cur["no"] else "-"
                        log(f"📍 진행도 {_no}: {hit['name']}")
                        self._save_progress(s.get("memo", ""), _no, hit["name"])
                        status(f"📍 진행도 {_no}: {hit['name']}")
                        try:
                            _si = self.steps.index(s)
                            self._stage_mark = (_si, hit["name"])
                            self.ui(lambda _i=_si: self.refresh_list(current=_i, keep_sel=False))
                        except Exception:
                            pass
                res = fire_rules(always_rules, "규칙") if always_rules else None
                if res == "finish":
                    return True
                if res:
                    last_progress = last_real = time.perf_counter()
                    continue

                if ptr < len(items):
                    it = items[ptr]
                    if it["type"] not in IMAGE_STEPS:
                        if it["type"] == "type_text":
                            self.kb.type(it.get("text", ""))
                        elif it["type"] == "key":
                            self._tap(*parse_key_combo(it["key"]))
                        elif it["type"] == "click_pos" and not pos_missing(it):
                            self._click(int(it["x"]), int(it["y"]), it.get("clicks", 1))
                        elif it["type"] == "sleep":
                            self._wait(it.get("seconds", 1))
                        ptr += 1
                        last_progress = time.perf_counter()
                        continue

                    def look(x):
                        sp = {"pos": None, "radius": 0, "threshold": x.get("threshold", 0.85)}
                        if x.get("pos"):
                            ox, oy = x.get("offset_x", 0), x.get("offset_y", 0)
                            sp["pos"] = [x["pos"][0] - ox, x["pos"][1] - oy]
                            sp["radius"] = x.get("radius", 120) or 0
                        return self._match(sp, templates[x["image"]], frame)

                    # ② 녹화 동작: 앞으로 window개 중 보이는 것
                    hit = None
                    for j in range(ptr, min(len(items), ptr + window)):
                        if items[j]["type"] not in IMAGE_STEPS:
                            break
                        if j > ptr and j in repeat:
                            continue
                        p = look(items[j])
                        if p is not None:
                            hit = (j, p)
                            break
                    if hit:
                        j, p = hit
                        x = items[j]
                        self._click(p[0] + x.get("offset_x", 0), p[1] + x.get("offset_y", 0), x.get("clicks", 1))
                        ptr = j + 1
                        last_progress = last_real = time.perf_counter()
                        status(f"▶ 스마트 재생 {ptr}/{len(items)}  (F8 정지)")
                        self._wait(after)
                        continue
                    # ③ 반복 동작
                    fired = False
                    for k in common:
                        if now - common_used.get(k, 0) < 1.5:
                            continue
                        x = items[k]
                        p = look(x)
                        if p is not None:
                            self._click(p[0] + x.get("offset_x", 0), p[1] + x.get("offset_y", 0),
                                        x.get("clicks", 1))
                            common_used[k] = now
                            fired = True
                            self._wait(after)
                            break
                    if fired:
                        continue
                # ④ 도움 규칙 (한동안 진행 없을 때)
                if assist_rules and now - last_progress > assist_after:
                    res = fire_rules(assist_rules, "도움")
                    if res == "finish":
                        return True
                    if res:
                        continue
                # ⑤ 녹화 위치 그대로 클릭하고 넘어감 (걷기 등)
                if ptr < len(items):
                    it = items[ptr]
                    waited = now - last_progress
                    limit = max(fmin, float(it.get("gap", 2.0)) * factor) if factor > 0 else None
                    if ptr in repeat and waited > max(fmin, float(it.get("gap", 2.0)) * max(factor, 1.0)):
                        ptr += 1
                        last_progress = time.perf_counter()
                        continue
                    if limit is not None and waited > limit and it.get("pos"):
                        self._click(int(it["pos"][0]), int(it["pos"][1]), it.get("clicks", 1))
                        status(f"▶ 스마트 재생 {ptr + 1}/{len(items)} · 녹화 위치 클릭  (F8 정지)")
                        ptr += 1
                        last_progress = last_real = time.perf_counter()
                        self._wait(after)
                        continue
                elif not always_rules and not assist_rules:
                    return True          # 녹화 끝 + 규칙 없음 → 끝
                if idle > 0 and now - last_real > idle:
                    return f"스마트 재생: {int(idle)}초 동안 진행이 없어 멈춤"
                if now - last_real > 20:
                    el = int(now - last_real)
                    status(f"⏳ {el}초째 맞는 규칙 없음 — 계속 확인 중  ({min(ptr + 1, len(items))}/{len(items)})"
                           "  (F8 정지)")
                time.sleep(0.15)
            return True
        finally:
            sct.close()

    # ================= 장면 모으기 =================
    @staticmethod
    def _region_file():
        return os.path.join(BASE_DIR, "게임화면영역.txt")

    def _load_region(self):
        try:
            with open(self._region_file(), encoding="utf-8") as f:
                v = [int(x) for x in f.read().split()]
            return tuple(v[:4]) if len(v) >= 4 else None
        except Exception:
            return None

    def select_scene_region(self):
        """멈춘 화면 위에서 게임 화면(1280x720 부분)을 드래그해서 지정"""
        if self.running:
            return
        self.root.withdraw()
        self.root.after(350, self._region_overlay)

    def _region_overlay(self):
        import base64
        with mss.mss() as sct:
            mon = sct.monitors[0]
            shot = cv2.cvtColor(np.array(sct.grab(mon)), cv2.COLOR_BGRA2BGR)
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.geometry(f"{mon['width']}x{mon['height']}+{mon['left']}+{mon['top']}")
        top.attributes("-topmost", True)
        cv = tk.Canvas(top, cursor="cross", highlightthickness=0, bg="black")
        cv.pack(fill="both", expand=True)
        ok, buf = cv2.imencode(".png", shot)
        photo = tk.PhotoImage(data=base64.b64encode(buf.tobytes()))
        top._photo = photo
        cv.create_image(0, 0, image=photo, anchor="nw")
        cv.create_rectangle(0, 0, mon["width"], 70, fill="black", stipple="gray50", outline="")
        cv.create_text(mon["width"] // 2, 35, text="게임 화면 부분(1280x720)을 드래그하세요  (취소: ESC)",
                       fill="white", font=("맑은 고딕", 18, "bold"))
        size_txt = cv.create_text(mon["width"] // 2, 90, text="", fill="yellow", font=("맑은 고딕", 14, "bold"))
        st = {"x": 0, "y": 0, "rect": None}

        def press(e):
            st["x"], st["y"] = e.x, e.y
            st["rect"] = cv.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=2)

        def drag(e):
            if st["rect"]:
                cv.coords(st["rect"], st["x"], st["y"], e.x, e.y)
                cv.itemconfigure(size_txt, text=f"{abs(e.x - st['x'])} x {abs(e.y - st['y'])}")

        def release(e):
            x1, x2 = sorted((st["x"], e.x))
            y1, y2 = sorted((st["y"], e.y))
            top.destroy()
            self.root.deiconify()
            if x2 - x1 < 50 or y2 - y1 < 50:
                self.set_status("영역 지정 취소", "#dfe6e9")
                return
            self.scene_region = (mon["left"] + x1, mon["top"] + y1, x2 - x1, y2 - y1)
            with open(self._region_file(), "w", encoding="utf-8") as f:
                f.write(" ".join(str(v) for v in self.scene_region))
            self.set_status(f"게임 화면 영역 저장: {x2 - x1} x {y2 - y1} (위치 {self.scene_region[0]}, "
                            f"{self.scene_region[1]})", "#55efc4")

        def cancel(_=None):
            top.destroy()
            self.root.deiconify()
        cv.bind("<ButtonPress-1>", press)
        cv.bind("<B1-Motion>", drag)
        cv.bind("<ButtonRelease-1>", release)
        top.bind("<Escape>", cancel)
        top.focus_force()

    def toggle_collect(self):
        if not self.collecting and not self.scene_region:
            if not messagebox.askyesno("게임 화면 영역", "아직 게임 화면 영역을 지정하지 않았습니다.\n"
                                                    "지금 지정할까요? (아니오 = 화면 전체 저장)"):
                pass
            else:
                self.select_scene_region()
                return
        self.collecting = not self.collecting
        if self.collecting:
            os.makedirs(SCENE_DIR, exist_ok=True)
            n = self._next_scene_no() - 1
            self.set_status(f"📸 장면 모으기 켜짐 — 게임에서 F6 누를 때마다 저장 (지금 {n}장)", "#a29bfe")
        else:
            self.set_status(f"📸 장면 모으기 꺼짐 — {self._next_scene_no() - 1}장 저장됨", "#dfe6e9")

    def _next_scene_no(self):
        nums = [int(os.path.splitext(f)[0]) for f in os.listdir(SCENE_DIR)
                if f.lower().endswith(".png") and os.path.splitext(f)[0].isdigit()] if os.path.isdir(SCENE_DIR) else []
        return max(nums, default=0) + 1

    def _save_scene(self):
        try:
            os.makedirs(SCENE_DIR, exist_ok=True)
            with mss.mss() as sct:
                if self.scene_region:
                    l, t, w, h = self.scene_region
                    mon = {"left": l, "top": t, "width": w, "height": h}   # 게임 화면만
                else:
                    mon = sct.monitors[0]
                shot = cv2.cvtColor(np.array(sct.grab(mon)), cv2.COLOR_BGRA2BGR)
            n = self._next_scene_no()
            imwrite(os.path.join(SCENE_DIR, f"{n}.png"), shot)
            # 이 사진의 왼쪽 위가 실제 화면에서 어디인지 기록 (좌표 계산용)
            with open(os.path.join(SCENE_DIR, "화면정보.txt"), "w", encoding="utf-8") as f:
                f.write(f"left={mon['left']} top={mon['top']} width={mon['width']} height={mon['height']}\n")
            if sys.platform == "win32":
                try:
                    import winsound
                    winsound.MessageBeep()
                except Exception:
                    pass
            self.ui(lambda n=n: self.set_status(f"📸 {n}.png 저장 — 계속 F6 (끄려면 버튼 다시)", "#a29bfe"))
        except Exception as e:
            self.ui(lambda e=e: self.set_status(f"저장 실패: {e}", "#fab1a0"))

    def open_scene_dir(self):
        os.makedirs(SCENE_DIR, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(SCENE_DIR)

    # ================= 따라하기 녹화 =================
    def toggle_teach(self):
        if self.running:
            return
        if self.teaching:
            self.teaching = False
            self.set_status(f"녹화 끝: {self.teach_added}개 단계 등록", "#55efc4")
            a, b = self.teach_start, self.teach_insert
            tgt = getattr(self, "teach_target", None)
            self.teach_target = None
            if tgt is not None and tgt in self.steps and b > a:
                # 선택해 둔 스마트 재생 단계 안에 채워 넣기 (도움 규칙 등 설정은 유지)
                pos = self.steps.index(tgt)
                tmp_memo = tgt.get("memo")
                self.wrap_smart(a, b, memo=tmp_memo)
                new = self.steps[a]
                tgt["items"] = tgt.get("items", []) + new["items"]
                del self.steps[a]
                if "녹화 필요" in (tgt.get("memo") or ""):
                    tgt["memo"] = f"스마트 재생 — {time.strftime('%m/%d %H:%M')} 녹화"
                self.refresh_list(keep_sel=False)
                self._select([pos])
                self.set_status(f"녹화 끝: {pos + 1}번 스마트 재생에 {b - a}개 동작을 채웠습니다. [저장]하세요",
                                "#55efc4")
                return
            if b - a >= 2 and messagebox.askyesno(
                    "스마트 재생으로 묶기",
                    f"방금 녹화한 {b - a}개 동작을 '스마트 재생' 하나로 묶을까요? (추천)\n\n"
                    "· 다음에 누를 걸 화면에서 찾아서 누르고, 순서가 좀 달라져도 따라갑니다\n"
                    "· 대화 끝내기처럼 여러 번 누른 건 보일 때마다 알아서 누릅니다\n"
                    "· 그림으로 못 찾는 건(걷기 등) 녹화 때 시간만큼 기다렸다가 그 위치를 누릅니다"):
                self.wrap_smart(a, b, memo=f"스마트 재생 — {time.strftime('%m/%d %H:%M')} 녹화")
            return
        idx = self.selected_index()
        self.teach_insert = len(self.steps) if idx is None else idx + 1
        self.teach_start = self.teach_insert
        self.teach_target = None
        if idx is not None and self.steps[idx]["type"] == "smart":
            self.teach_target = self.steps[idx]
            if self.steps[idx].get("items") and not messagebox.askyesno(
                    "이어서 녹화", "이 스마트 재생 뒤에 이어서 녹화할까요?\n(아니오 = 녹화 취소)"):
                return
        self.teach_added = 0
        self.teaching = True
        self.set_status(f"🎥 녹화 중 — 게임을 진행하세요. {self.teach_insert + 1}번부터 쌓입니다 (F7 끝)", "#ff7675")

    def _on_teach_click(self, x, y, button, pressed):
        if not self.teaching or not pressed or button != mouse.Button.left:
            return
        wx, wy, ww, wh = self.win_rect
        if wx <= x <= wx + ww and wy <= y <= wy + wh:
            return   # 이 프로그램 창 클릭은 무시
        # 클릭한 '그 순간' 화면을 찍어둠 (처리는 별도 스레드에서)
        sct = getattr(self._tl, "sct", None)
        if sct is None:
            sct = self._tl.sct = mss.mss()
        mon = sct.monitors[0]
        shot = np.array(sct.grab(mon))
        self.teach_q.put(("click", x, y, time.time(), shot, mon["left"], mon["top"]))

    @staticmethod
    def _unique_patch(shot, px, py):
        """클릭 지점 주변을 잘라내되, 화면에 비슷한 곳이 또 있으면 점점 크게 자름"""
        gray = cv2.cvtColor(shot, cv2.COLOR_BGRA2GRAY)
        H, W = gray.shape
        best = None
        for w, h in ((110, 50), (180, 80), (280, 130), (400, 180)):
            w, h = min(w, W), min(h, H)
            x1 = min(max(px - w // 2, 0), W - w)
            y1 = min(max(py - h // 2, 0), H - h)
            tpl = gray[y1:y1 + h, x1:x1 + w]
            if tpl.std() < 3:   # 단색 영역은 판별 불가 → 더 크게
                continue
            res = cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED)
            ry1, ry2 = max(y1 - h // 2, 0), y1 + h // 2 + 1
            rx1, rx2 = max(x1 - w // 2, 0), x1 + w // 2 + 1
            res[ry1:ry2, rx1:rx2] = -1   # 자기 자신 위치 제외
            second = float(res.max()) if res.size else -1
            best = (x1, y1, w, h, second < 0.9)
            if second < 0.9:
                break
        if best is None:
            w, h = min(180, W), min(80, H)
            best = (min(max(px - w // 2, 0), W - w), min(max(py - h // 2, 0), H - h), w, h, False)
        x1, y1, w, h, unique = best
        crop = cv2.cvtColor(shot[y1:y1 + h, x1:x1 + w], cv2.COLOR_BGRA2BGR)
        return crop, px - (x1 + w // 2), py - (y1 + h // 2), unique

    def _teach_worker(self):
        last_click = None
        n = 0
        while True:
            item = self.teach_q.get()
            try:
                if item[0] == "click":
                    _, x, y, t, shot, left, top = item
                    # 더블클릭이면 앞 단계를 더블클릭으로 바꿈
                    if last_click and t - last_click[0] < 0.4 and abs(x - last_click[1]) < 6 \
                            and abs(y - last_click[2]) < 6:
                        self.ui(lambda st=last_click[3]: (st.__setitem__("clicks", 2), self.refresh_list()))
                        last_click = None
                        continue
                    crop, ox, oy, unique = self._unique_patch(shot, x - left, y - top)
                    n += 1
                    while True:
                        fname = time.strftime("퀘_%m%d_%H%M%S") + f"_{n:03d}.png"
                        if not img_exists((fname)):
                            break
                        n += 1
                    imwrite(img_path(fname), crop)
                    step = img(f"자동{'' if unique else ' ⚠ 비슷한 곳 있음'}", fname, timeout=30)
                    step["offset_x"], step["offset_y"] = int(ox), int(oy)
                    step["pos"] = [int(x), int(y)]          # 녹화 때 실제 클릭 좌표 (크로스체크용)
                    step["radius"] = 120
                    step["fallback"] = True
                    step["t"] = t
                    last_click = (t, x, y, step)
                    self.ui(lambda st=step: self._insert_taught(st))
                else:
                    key = item[1]
                    last_click = None
                    if isinstance(key, keyboard.Key):
                        if key.name.split("_")[0] in ("ctrl", "alt", "shift", "cmd"):
                            continue
                        self.ui(lambda k=key.name: self._insert_taught({"type": "key", "key": k, "memo": "자동"}))
                    elif getattr(key, "char", None) and key.char.isprintable():
                        self.ui(lambda c=key.char: self._insert_taught_char(c))
            except Exception as e:
                self.ui(lambda e=e: self.set_status(f"녹화 처리 오류: {e}", "#fab1a0"))

    def _insert_taught(self, step):
        pos = min(self.teach_insert, len(self.steps))
        self.steps.insert(pos, step)
        self.teach_insert = pos + 1
        self.teach_added += 1
        self.refresh_list(keep_sel=False)
        self.tree.see(str(pos))
        self.set_status(f"🎥 녹화 중 — {self.teach_added}개 등록 (F7 끝)", "#ff7675")

    def _insert_taught_char(self, ch):
        pos = min(self.teach_insert, len(self.steps))
        prev = self.steps[pos - 1] if pos > 0 else None
        if prev and prev["type"] == "type_text" and prev.get("memo") == "자동":
            prev["text"] += ch
            self.refresh_list(keep_sel=False)
        else:
            self._insert_taught({"type": "type_text", "text": ch, "memo": "자동"})

    def _last_csv_account(self):
        try:
            with open(ACCOUNTS_CSV, encoding="utf-8-sig") as f:
                rows = list(csv.reader(f))
            if len(rows) >= 2 and len(rows[-1]) >= 4:
                return {"id": rows[-1][1], "pw": rows[-1][2], "name": rows[-1][3]}
        except Exception:
            pass
        return None

    def start_from_selected(self):
        if self.running:
            return
        idx = self.selected_index()
        if idx is None:
            messagebox.showinfo("알림", "시작할 단계를 목록에서 선택하세요.")
            return
        if idx == 0:
            self.start()
            return
        acc = self.last_acc or self._last_csv_account()
        if acc:
            ans = messagebox.askyesnocancel(
                "어떤 계정으로?",
                f"{idx + 1}단계부터 시작합니다.\n\n"
                f"직전 계정으로 이어서 할까요?\n"
                f"  아이디: {acc['id']}\n  비밀번호: {acc['pw']}\n  캐릭터명: {acc['name']}\n\n"
                "예 = 이 계정으로 이어서 / 아니오 = 새 랜덤 계정")
            if ans is None:
                return
            if not ans:
                acc = None
        self.start(from_index=idx, resume_acc=dict(acc) if acc else None)

    def start(self, from_index=0, resume_acc=None):
        if self.running:
            return
        if not getattr(self, "_chain_starting", False):
            self._chain_mode = ""          # 손으로 시작 → 자동 넘어가기 기록 지움
        self._chain_starting = False
        if last_no_day() != game_day_start() and acc_renumber_by_access():
            # 새 날(05시 지남) 처음 실행 → 오래 접속 안 한 순으로 순번 다시 매기고 1번부터
            self.start_no_var.set("1")
            self._refresh_last_no()
            try:
                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + "🔢 새 날 → 순번 다시 매김 (가장 오래 접속 안 한 캐릭터가 1번)\n")
            except Exception:
                pass
        try:
            self._start_no = max(0, int(str(self.start_no_var.get()).strip()))
        except Exception:
            self._start_no = 0
        _ln, _lid = last_no_load()
        if _lid == "(직접지정)" and self._start_no == _ln + 1:
            self._force_no = self._start_no          # [💾 저장]한 번호 그대로 시작
        try:
            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + f"▶ 시작 (ver.{APP_VERSION}) · 시작 순번 칸 {self._start_no}"
                        + (" · 💾 저장한 번호 그대로" if getattr(self, "_force_no", 0) else
                           f" · 저장 기록: {_ln}번 {_lid}") + "\n")
        except Exception:
            pass
        if self.teaching:
            messagebox.showinfo("알림", "따라하기 녹화 중입니다. F7로 먼저 끝내세요.")
            return
        if not self.steps:
            messagebox.showinfo("알림", "단계가 없습니다. [기본 시나리오 만들기]를 누르세요.")
            return
        rule_skip = []
        missing = [f"{i + 1}. {s.get('memo') or s.get('image')}" for i, s in enumerate(self.steps)
                   if (s["type"] not in ("watch", "smart") and any(req and not img_exists((f)) for _, f, req in step_images(s)))
                   or (s["type"] == "smart" and any(not img_exists(it.get("image", "")) for it in s.get("items", [])
                                                    if it["type"] in IMAGE_STEPS))
                   or pos_missing(s)
                   or smart_needs_rec(s)
                   or (s["type"] == "watch" and s.get("end_image") and not img_exists(s["end_image"]))]
        for i, st in enumerate(self.steps):
            if st["type"] in ("watch", "smart"):
                rs = st.get("rules", []) if st["type"] == "watch" else \
                    [r for x in smart_rule_sets(st) for r in x]
                skipped = [r.get("memo") for r in rs if rule_missing(r)]
                if skipped:
                    rule_skip.append(f"{i + 1}단계: " + ", ".join(skipped))
        if missing:
            messagebox.showwarning("이미지 없음", "아래 단계의 이미지를 먼저 지정하세요:\n\n" + "\n".join(missing))
            return
        if rule_skip:
            # 그림 없는 규칙은 막지 않고 건너뜀 (알려만 줌)
            self.set_status("그림 없는 규칙은 건너뜀: " + " / ".join(rule_skip)[:120], "#ffeaa7")
        for i, s in enumerate(self.steps):
            if s["type"] == "check_error" and self._find_step_by_image(s.get("goto_image", "")) is None:
                messagebox.showwarning("설정 오류", f"{i + 1}단계: 실패 시 돌아갈 단계를 찾을 수 없습니다.\n"
                                                  "더블클릭해서 '돌아갈 단계 번호'를 지정하세요.")
                return
        try:
            prefix = self.id_prefix.get().strip()
            cfg = {
                "repeat": int(self.repeat.get()),
                "step_gap": float(self.step_gap.get()),
                "loop_gap": float(self.loop_gap.get()),
                "prefix": prefix,
                "id_len": int(self.id_len.get()),
                "pw_len": int(self.pw_len.get()),
                "name_len": int(self.name_len.get()),
                "game_keys": self.type_mode.get().startswith("게임"),
                "keep_going": bool(self.keep_going.get()),
                "acc_source": getattr(self, "acc_source", "random"),
            }
        except (tk.TclError, ValueError):
            messagebox.showerror("오류", "실행 설정 숫자를 확인하세요.")
            return
        err = None
        if not 3 <= cfg["id_len"] <= 8:
            err = "아이디 길이는 3~8"
        elif not 8 <= cfg["pw_len"] <= 32:
            err = "비밀번호 길이는 8~32"
        elif not 2 <= cfg["name_len"] <= 8:
            err = "캐릭터명 길이는 2~8"
        elif prefix and not re.fullmatch(r"[A-Za-z0-9_]+", prefix):
            err = "아이디 앞글자는 영문/숫자/밑줄만"
        elif len(prefix) >= cfg["id_len"]:
            err = "아이디 앞글자가 아이디 길이보다 짧아야 합니다"
        if err:
            messagebox.showerror("설정 오류", err)
            return
        set_laptop(getattr(self, "_pc_mode", "데스크탑용") == "노트북용")
        run_steps = lap_transform_steps(self.steps) if LAPTOP and lap_info() else self.steps
        templates = {}
        for s in run_steps:
            for _, f, _ in step_images(s):
                if f and f not in templates and img_exists((f)):
                    templates[f] = imread_gray(img_path(f))
        self.stop_flag.clear()
        self.running = True
        threading.Thread(target=self._worker,
                         args=([dict(s) for s in run_steps], templates, cfg, from_index, resume_acc),
                         daemon=True).start()

    def stop(self):
        self.stop_flag.set()

    # ---------- 자동 업데이트 (kenpa 저장소) ----------
    def _git(self, *args, timeout=60):
        import subprocess
        kw = {}
        if sys.platform == "win32":
            kw["creationflags"] = 0x08000000          # 검은 창 안 띄움
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        # 매크로를 관리자 권한으로 켜면 git이 '다른 사용자 폴더'라며 거부함 → safe.directory 로 허용
        r = subprocess.run(["git", "-c", "safe.directory=*", "-C", BASE_DIR] + list(args),
                           capture_output=True, text=True, encoding="utf-8", errors="ignore",
                           timeout=timeout, env=env, **kw)
        self._git_err = (r.stderr or "").strip().splitlines()[-1:] or [""]
        self._git_err = self._git_err[0][:160]
        return r.returncode, (r.stdout or "").strip()

    def _upd_check(self):
        """1분마다 저장소에 새 버전이 있는지 확인 → 있으면 팝업"""
        def work():
            try:
                if not os.path.isdir(os.path.join(BASE_DIR, ".git")):
                    self._upd_note("업데이트 확인 안 됨: 이 폴더에 깃 연결이 없음 → 이 폴더에서 업데이트.bat 한 번 눌러 주세요")
                    return
                try:
                    rc = self._git("fetch", "-q", "origin", "main")[0]
                except FileNotFoundError:
                    self._upd_note("업데이트 확인 안 됨: git 프로그램을 못 찾음 (Git 설치 필요)")
                    return
                except Exception as e:
                    self._upd_note(f"업데이트 확인 안 됨: {e}")
                    return
                if rc != 0:
                    self._upd_note("업데이트 확인 안 됨: 깃허브 연결 실패 → " + (getattr(self, "_git_err", "") or "이유 모름"))
                    return
                self._upd_note("")
                head = self._git("rev-parse", "HEAD")[1]
                remote = self._git("rev-parse", "origin/main")[1]
                if not remote or head == remote or getattr(self, "_upd_asked", None) == remote:
                    return
                # 내 쪽이 더 새 것이면(원격이 내 조상) 묻지 않음
                if self._git("merge-base", "--is-ancestor", "origin/main", "HEAD")[0] == 0:
                    return
                subj = self._git("log", "-1", "--format=%s", "origin/main")[1]
                self._upd_asked = remote
                self.ui(lambda: self._upd_prompt(subj))
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()
        try:
            self.root.after(60 * 1000, self._upd_check)
        except Exception:
            pass

    def _upd_note(self, msg):
        """업데이트 확인이 안 되는 이유 → 실행기록에 한 번만 적기 (같은 이유 반복 안 함)"""
        if msg == getattr(self, "_upd_last_note", ""):
            return
        self._upd_last_note = msg
        if not msg:
            return
        try:
            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + "⚠ " + msg + f"  (폴더: {BASE_DIR})\n")
        except Exception:
            pass

    def _upd_prompt(self, subj):
        was = bool(self.running)
        msg = (f"새 버전이 올라왔습니다.\n\n  {subj}\n\n지금 업데이트하고 매크로를 다시 켤까요?"
               + ("\n\n(돌리는 중이면: 멈춤 → 업데이트 → 다시 켜서 이어서 실행)" if was else ""))
        # 게임 창들 뒤에 숨어서 안 보이는 일 없게: 매크로 창을 맨 위로 올리고 팝업
        try:
            if self.root.state() == "iconic":
                self.root.deiconify()
            self.root.attributes("-topmost", True)
            self.root.lift()
            self.root.focus_force()
        except Exception:
            pass
        # 5초 뒤 저절로 업데이트 (일일이 안 눌러도 됨) — [이번엔 안 함]을 누르면 이 버전은 건너뜀
        res = {"ok": True}
        d = tk.Toplevel(self.root)
        d.title("매클 업데이트")
        d.attributes("-topmost", True)
        ttk.Label(d, text=f"새 버전이 올라왔습니다.\n\n  {subj}"[:300], wraplength=460, justify="left").pack(padx=16, pady=(14, 6))
        cnt = tk.StringVar()
        ttk.Label(d, textvariable=cnt, font=("맑은 고딕", 12, "bold")).pack(padx=16, pady=6)
        bf = ttk.Frame(d)
        bf.pack(pady=(4, 12))
        left = [5]

        def _close(ok):
            res["ok"] = ok
            try:
                d.destroy()
            except Exception:
                pass
        ttk.Button(bf, text="지금 업데이트", command=lambda: _close(True)).pack(side="left", padx=6)
        ttk.Button(bf, text="이번엔 안 함", command=lambda: _close(False)).pack(side="left", padx=6)

        def _tick():
            if not d.winfo_exists():
                return
            if left[0] <= 0:
                _close(True)
                return
            cnt.set(f"{left[0]}초 뒤 업데이트합니다" + (" (지금 계정 끝나면 업데이트 → 다시 켜서 이어서)" if was else ""))
            left[0] -= 1
            d.after(1000, _tick)
        _tick()
        try:
            d.lift()
            d.focus_force()
            self.root.wait_window(d)
        finally:
            try:
                self.root.attributes("-topmost", False)
            except Exception:
                pass
        if not res["ok"]:
            return

        hunting = bool(getattr(self, "_hunting", False))
        reviving = bool(getattr(self, "_reviving", False))
        towering = bool(getattr(self, "_towering", False))

        def work():
            try:
                if self.running and not getattr(self, "_recovering", False) and not hunting:
                    # 하던 계정은 끝까지 하고 멈춤 (중간에 끊으면 그 계정 게임 창이 남아 창이 3개 됨)
                    self._upd_pending = True
                    self.ui(lambda: self.status.set("업데이트: 지금 계정 끝나면 업데이트 (최대 10분)"))
                    end = time.time() + 600
                    while self.running and time.time() < end:
                        time.sleep(0.5)
                if self.running:
                    self.stop_flag.set()
                    self.ui(lambda: self.status.set("업데이트: 지금 하던 것 멈추는 중..."))
                    end = time.time() + 120
                    while self.running and time.time() < end:
                        time.sleep(0.5)
                self._upd_pending = False
                if not hunting:
                    try:
                        self._ensure_prev_closed()        # 하던 계정 게임 창은 끄고 (다시 켜면 다음 계정부터)
                    except Exception:
                        pass
                rc, out = self._git("reset", "-q", "--hard", "origin/main")
                if rc != 0:
                    self.ui(lambda: messagebox.showerror("매클 업데이트", "업데이트 실패 (git). 업데이트.bat 으로 해 주세요."))
                    return
                try:
                    with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + f"⬆ 업데이트 → {subj} · 다시 켬\n")
                except Exception:
                    pass
                args = [sys.executable, os.path.abspath(__file__)]
                if getattr(self, "cur_path", None):
                    args.append(self.cur_path)
                if hunting:
                    args.append("--tower" if towering else ("--revive" if reviving else "--hunt"))             # 본케 사냥 중이었음 → 다시 켜면 본케 사냥 이어서 (시나리오2 X)
                elif was:
                    args.append("--autostart")
                self.ui(lambda: self._restart(args))
            except Exception as e:
                self.ui(lambda: messagebox.showerror("매클 업데이트", f"업데이트 실패: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def _restart(self, args):
        import subprocess
        try:
            kw = {}
            if sys.platform == "win32":
                kw["creationflags"] = 0x00000008      # DETACHED_PROCESS
            subprocess.Popen(args, cwd=BASE_DIR, **kw)
        finally:
            try:
                self.root.destroy()
            except Exception:
                pass
            os._exit(0)

    def _corner(self):
        x, y = self.ms.position
        if x <= 2 and y <= 2:
            self.stop_flag.set()
            return True
        return False

    def _wait(self, seconds):
        end = time.perf_counter() + seconds
        while not self.stop_flag.is_set():
            if self._corner():
                return False
            remain = end - time.perf_counter()
            if remain <= 0:
                return True
            time.sleep(min(remain, 0.05))
        return False

    def _click(self, x, y, clicks):
        _h = getattr(self, "_auto_h", None)
        if _h and abs(_h["p"][0] - x) <= 30 and abs(_h["p"][1] - y) <= 30:
            _h["on"] = time.perf_counter()    # AUTO를 방금 눌렀음 → 2.5초 동안은 다시 안 누름 (켜지는 데 시간 걸림)
        self.last_click = (int(x), int(y))
        self.ms.position = (x + 1, y)
        time.sleep(0.03)
        self.ms.position = (x, y)
        time.sleep(0.08)
        for _ in range(clicks):
            self.ms.press(mouse.Button.left)
            time.sleep(0.06)
            self.ms.release(mouse.Button.left)
            time.sleep(0.08)

    def _new_client_rect(self):
        """이번 계정의 새 게임 창 영역 (왼, 위, 오른, 아래)
        ① 이번 계정에서 이미 찾아 둔 창(핸들)이 살아 있으면 그 창
        ② 제목이 딱 '리니지M'(캐릭터 이름이 아직 안 붙은 창) 중 가장 큰 창 → 핸들 기억
           (본캐·ewfw는 제목에 이름이 붙어 있어서 크기가 커도 절대 안 잡힘)
        ③ 그것도 없으면: 이름 없는 큰 창 / 화면에서 직접 찾기"""
        self._new_client_hwnd = None
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                u = ctypes.windll.user32
                wins = []

                @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
                def cb(h, _l):
                    if u.IsWindowVisible(h):
                        n = u.GetWindowTextLengthW(h)
                        if n:
                            b = ctypes.create_unicode_buffer(n + 1)
                            u.GetWindowTextW(h, b, n + 1)
                            t = b.value.strip()
                            if t.startswith("리니지M"):
                                r = wintypes.RECT()
                                u.GetWindowRect(h, ctypes.byref(r))
                                # 작아진 창(해상도가 작게 저장된 계정, 가로 400 정도)도 잡히게 작은 기준
                                if r.right - r.left > 150 and r.bottom - r.top > 80:
                                    wins.append((r.left, r.top, r.right, r.bottom, h, t))
                    return True
                u.EnumWindows(cb, 0)
                pick = None
                keep = getattr(self, "_client_hwnd", None)
                if keep:
                    pick = next((w for w in wins if w[4] == keep), None)
                if pick is None:
                    # 이름 없는 '리니지M' 창 중 큰 것(가로 900 이상)만 — 작게 둔 ewfw 창은 제외
                    pre = getattr(self, "_pre_hwnds", None)
                    if pre is not None:
                        # 접속 버튼 누르기 직전에 이미 있던 창(ewfw·본캐)은 빼고, 새로 생긴 창만
                        fresh = [w for w in wins if w[4] not in pre and w[2] - w[0] >= 600
                                 and not any(k in w[5] for k in ("악몽", "ewfw", "ewjw"))]
                    else:
                        # F9/다시 켠 뒤 (접속 전 창 목록이 없음): 마지막에 쓰던 새 창 → 없으면 위쪽 가운데에 있는 '리니지M' 창
                        fresh = []
                        try:
                            _saved = int(open(os.path.join(BASE_DIR, "새창.txt")).read().strip())
                            fresh = [w for w in wins if w[4] == _saved]
                        except Exception:
                            pass
                        if not fresh:
                            plain = [w for w in wins if w[5] == "리니지M" and w[2] - w[0] >= 600]
                            if plain:
                                with mss.mss() as _sc:
                                    _ms = _sc.monitors[1:]
                                def _topcenter_dist(w):
                                    cx_ = (w[0] + w[2]) / 2
                                    m_ = min(_ms, key=lambda m: abs(m["left"] + m["width"] / 2 - cx_))
                                    return abs(m_["left"] + m_["width"] / 2 - cx_) + abs(w[1] - m_["top"]) * 2
                                fresh = [min(plain, key=_topcenter_dist)]
                    if fresh:
                        pick = max(fresh, key=lambda w: (w[2] - w[0]) * (w[3] - w[1]))
                        self._client_hwnd = pick[4]              # 이번 계정 창으로 기억
                        try:
                            with open(os.path.join(BASE_DIR, "새창.txt"), "w") as _f:
                                _f.write(str(int(pick[4])))
                        except Exception:
                            pass
                if pick is None and not keep:
                    # 이름 없는 창이 없을 때만: 본캐·ewfw(이름에 악몽/ewfw)를 뺀 큰 창
                    others = [w for w in wins if w[2] - w[0] >= 600 and w[4] not in (pre or ())
                              and not any(k in w[5] for k in ("악몽", "ewfw", "ewjw"))]
                    if others:
                        with mss.mss() as sc:
                            m = sc.monitors[1]
                        cx, cy = m["left"] + m["width"] / 2, m["top"] + m["height"] / 2
                        pick = min(others, key=lambda r: ((r[0] + r[2]) / 2 - cx) ** 2 + ((r[1] + r[3]) / 2 - cy) ** 2)
                if pick is not None:
                    self._new_client_hwnd = pick[4]
                    # 이 에뮬레이터는 제목줄(리니지M·≡)이 따로 붙어 있어서 Windows 창 영역이 제목줄 아래부터임
                    # → 화면에서 이 창 위치에 맞는 제목줄을 찾아 그 영역(제목줄 포함)을 씀
                    sr = self._client_rect_from_screen(near=pick[:4])
                    if sr:
                        return sr
                    return pick[:4]
                if keep:
                    return None          # 기억한 창이 닫힘 → 다른 창을 대신 잡지 않음
                if getattr(self, "_pre_hwnds", None) is not None:
                    return None          # 접속 뒤 새 창이 아직 안 뜸(로딩 30초~1분) → 본캐·ewfw를 대신 잡지 않고 기다림
            except Exception:
                pass
        return self._client_rect_from_screen()

    def _client_rect_from_screen(self, near=None):
        try:
            tt = imread_gray(img_path("규_기준_타이틀.png")) if img_exists("규_기준_타이틀.png") else None
            mt = imread_gray(img_path("14a_메뉴.png")) if img_exists("14a_메뉴.png") else None
            if tt is None or mt is None:
                return None
            with mss.mss() as sc:
                mon = sc.monitors[0]
                g = cv2.cvtColor(np.array(sc.grab(mon)), cv2.COLOR_BGRA2GRAY)

            def peaks(t, thr=0.85):
                r = cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)
                h, w = t.shape[:2]
                out = []
                for _ in range(16):
                    _, mv, _, lc = cv2.minMaxLoc(r)
                    if mv < thr:
                        break
                    out.append((mon["left"] + lc[0] + w // 2, mon["top"] + lc[1] + h // 2))
                    r[max(0, lc[1] - h):lc[1] + h, max(0, lc[0] - w):lc[0] + w] = -1
                return out
            # 창이 비활성이면 ≡가 흐려짐 (Windows가 알려준 창 위치(near)가 있으면 더 낮춰도 안전)
            titles, menus = peaks(tt), peaks(mt, 0.6 if near is not None else 0.72)
            best = None
            for (ax, ay) in titles:
                same = [(mx, my) for (mx, my) in menus if abs(my - ay) <= 20 and mx > ax + 150]
                if not same:
                    continue
                mx, my = min(same, key=lambda p: p[0])          # 그 창의 ≡ (제목 오른쪽 첫 ≡)
                width = mx - ax
                if near is not None:
                    # Windows가 알려준 창(near)과 좌우가 맞는 제목줄만
                    L_, R_ = ax - 58, mx + 196
                    if abs(L_ - near[0]) > 60 or abs(R_ - near[2]) > 60 or abs((ay - 22) - near[1]) > 80:
                        continue
                    best = (width, ax, ay, mx)
                    break
                if best is None or width > best[0]:
                    best = (width, ax, ay, mx)
            if not best or (near is None and best[0] < 450):
                return None
            width, ax, ay, mx = best
            L, T = ax - 58, ay - 22
            R = mx + 196
            B = T + int((R - L) * 0.57)
            return (L, T, R, B)
        except Exception:
            return None

    def _find_touch_in_new(self, rect):
        """'화면을 터치해 주세요' 글자를 새 게임 창 안에서만 찾음 (작은 창·큰 창 글자 둘 다, 크기 여러 개)"""
        best = (None, None, 0.0)
        box = (rect[0] - 5, rect[1] - 5, rect[2] + 5, rect[3] + 5)
        for name, scales, thr in (("s2_touch.png", (1.0, 0.97, 1.03, 0.94, 1.06), 0.8),
                                  ("s2_touch2.png", (1.0, 0.97, 1.03, 0.94, 1.06), 0.8),
                                  ("09_화면터치.png", (1.0, 0.95, 1.05, 0.9, 1.1, 0.67, 0.42), 0.8)):
            if not img_exists(name):
                continue
            t0 = imread_gray(img_path(name))
            for k in scales:
                t = t0 if k == 1.0 else cv2.resize(t0, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
                x, y, sc = find_best_for_window(t, thr, box, None, strict=True)
                if x is not None:
                    return x, y, sc
                best = (None, None, max(best[2], sc))
        return best

    def _touch_new(self, s, log):
        """새 게임 창에 '화면을 터치해 주세요'가 뜰 때까지 기다렸다가
        ① 새 창 안에서만 찾고 ② 1초 뒤에도 같은 자리에 그대로 있는지 확인한 다음 ③ 누름
        (창이 뜨자마자/글자가 뜨기 전에 누르지 않음 → 본캐 창을 누르는 일 없음)"""
        if not self._wait(float(s.get("pre_wait", 3.0))):
            return True
        start = time.perf_counter()
        timeout = float(s.get("timeout", 180))
        first = None
        last_log = 0
        while not self.stop_flag.is_set():
            if self._corner():
                return True
            rect = self._new_client_rect()
            if rect is None:
                first = None
                if time.perf_counter() - last_log > 15:
                    last_log = time.perf_counter()
                    log("화면 터치: 새 게임 창 뜨기 기다리는 중")
            else:
                # 이미 클래스 선택 화면(사신 아이콘)이 떠 있으면 → 터치 필요 없음, 바로 다음(사신 누르기)으로
                if img_exists("11_사신.png"):
                    _box = (rect[0] - 5, rect[1] - 5, rect[2] + 5, rect[3] + 5)
                    if find_best_for_window(imread_gray(img_path("11_사신.png")), 0.8, _box, None, strict=True)[0] is not None:
                        log("화면 터치: 사신 아이콘이 이미 보임 → 터치 건너뛰고 바로 사신 선택")
                        return True
                x, y, sc = self._find_touch_in_new(rect)
                if x is None:
                    first = None
                elif first is None or abs(first[0] - x) > 8 or abs(first[1] - y) > 8:
                    first = (x, y, time.perf_counter())       # 처음 봄 → 1초 뒤에 다시 확인
                elif time.perf_counter() - first[2] >= 0.3:
                    log(f"화면 터치: 글자 확인 (일치도 {sc:.2f}) → 터치")
                    if not self._wait(0.05):
                        return True
                    rect = self._new_client_rect() or rect
                    self._activate_new_client()
                    x2, y2, _ = self._find_touch_in_new(rect)
                    if x2 is None:
                        first = None
                        continue
                    self._click(x2, y2, 1)
                    # 사신 아이콘이 뜨면 바로 다음 단계 / 2초 뒤에도 글자가 그대로면 한 번 더
                    _t_s = imread_gray(img_path("11_사신.png")) if img_exists("11_사신.png") else None
                    _end = time.perf_counter() + 2.0
                    while time.perf_counter() < _end and not self.stop_flag.is_set():
                        time.sleep(0.25)
                        rect = self._new_client_rect() or rect
                        if _t_s is not None and find_best_for_window(
                                _t_s, 0.8, (rect[0] - 5, rect[1] - 5, rect[2] + 5, rect[3] + 5), None, strict=True)[0] is not None:
                            return True
                    if self._find_touch_in_new(rect)[0] is not None:
                        log("화면 터치: 그대로 있음 → 한 번 더")
                        self._click(x2, y2, 1)
                    return True
            waited = time.perf_counter() - start
            if waited > timeout:
                return f"'화면을 터치해 주세요'를 {int(timeout)}초 동안 새 게임 창에서 못 찾음"
            time.sleep(0.4)
        return True

    def _save_progress(self, step_memo, no, name):
        """계정별 진행도 기록 (진행도기록.csv) — 어디까지 했는지 / 어디서 막혔는지 확인용"""
        try:
            path = os.path.join(BASE_DIR, "진행도기록.csv")
            new = not os.path.isfile(path)
            acc = getattr(self, "last_acc", None) or {}
            with open(path, "a", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["시간", "아이디", "단계", "진행도", "퀘스트"])
                w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), acc.get("id", ""),
                            step_memo.split(" (")[0], no, name])
        except Exception:
            pass

    def _auto_track(self, p):
        """스마트 재생 화면 확인마다 AUTO 버튼을 한 번씩 봐 둠 (마지막으로 켜져 보인 시각 기록)"""
        now = time.perf_counter()
        h = getattr(self, "_auto_h", None)
        if h is None or abs(h["p"][0] - p[0]) > 25 or abs(h["p"][1] - p[1]) > 25 or now - h["last"] > 3:
            h = {"p": p, "since": now, "on": -1e9, "last": now}
            self._auto_h = h
        try:
            if self._auto_is_on(*p):
                h["on"] = now
        except Exception:
            pass
        h["last"] = now

    def _auto_on_sure(self, cx, cy):
        """AUTO가 켜져 있으면 버튼 불빛이 깜빡여서(어두워지는 순간) 꺼진 걸로 잘못 볼 수 있음
        → 최근 2.5초 안에 한 번이라도 켜져 보였으면 '켜짐' (꺼짐은 2.5초 내내 꺼져 보일 때만)"""
        now = time.perf_counter()
        h = getattr(self, "_auto_h", None)
        if h and abs(h["p"][0] - cx) <= 25 and abs(h["p"][1] - cy) <= 25 and now - h["last"] < 1.5:
            if self._auto_is_on(cx, cy):
                h["on"] = now
                return True
            if now - h["on"] < AUTO_HOLD:
                return True
            if now - h["since"] >= AUTO_HOLD:
                return False
            wait_until = h["since"] + AUTO_HOLD      # 아직 본 시간이 짧음 → 마저 봄
        else:
            wait_until = now + AUTO_HOLD
        while time.perf_counter() < wait_until and not self.stop_flag.is_set():
            time.sleep(0.2)
            if self._auto_is_on(cx, cy):
                if h:
                    h["on"] = time.perf_counter()
                return True
        return False

    def _auto_is_on(self, cx, cy):
        """AUTO 버튼(cx, cy)이 켜졌는지: 버튼 테두리 '고리' 부분이 빙 둘러 주황색이면 켜짐
        (가운데 글자·주변 캐릭터 색은 안 봄 → 옆에 주황색 캐릭터가 있어도 안 헷갈림)"""
        try:
            K = float(lap_info().get("k", LAP_K)) if LAPTOP and lap_info() else 1.0
            r1, r0 = int(round(19 * K)), int(round(11 * K))
            K2 = K * K
            with mss.mss() as sc:
                im = np.array(sc.grab({"left": int(cx) - r1, "top": int(cy) - r1, "width": 2 * r1 + 1, "height": 2 * r1 + 1}))
            rgb = im[..., :3].astype(np.int32)
            B, G, R = rgb[..., 0], rgb[..., 1], rgb[..., 2]
            yy, xx = np.mgrid[-r1:r1 + 1, -r1:r1 + 1]
            d = np.sqrt(xx ** 2 + yy ** 2)
            ring = (d >= r0) & (d <= r1)
            # ① 가운데 'AUTO' 글자가 주황/빨강이면 켜짐 (꺼지면 흰 글자)
            txt = (np.abs(yy) <= 6 * K) & (np.abs(xx) <= 9 * K)
            red_txt = (R > 150) & (R - B > 70) & (R - G > 30) & txt
            if int(red_txt.sum()) >= 40 * K2:
                if img_exists("규_AUTO켜짐글자.png"):
                    _t = cv2.imread(img_path("규_AUTO켜짐글자.png"))
                    if _t is not None and _t.shape[0] < im.shape[0] and _t.shape[1] < im.shape[1]:
                        _sc = cv2.minMaxLoc(cv2.matchTemplate(np.ascontiguousarray(im[..., :3]), _t, cv2.TM_CCOEFF_NORMED))[1]
                        if _sc >= 0.7:          # 글자 모양이 'AUTO'일 때만 (옆 캐릭터 색 무시)
                            return True
            # ② 테두리 고리가 빙 둘러 주황색이면 켜짐
            org = (R > 170) & (G > 70) & (G < 200) & (B < 110) & (R - B > 90) & ring
            if int(org.sum()) < 110 * K2:
                return False
            # 고리 네 방향(위·아래·왼쪽·오른쪽) 모두에 주황색이 있어야 켜짐 (한쪽만 주황이면 캐릭터)
            quads = [org[:r1, :].sum(), org[r1 + 1:, :].sum(), org[:, :r1].sum(), org[:, r1 + 1:].sum()]
            return min(int(q) for q in quads) >= 15 * K2
        except Exception:
            return False

    def _is_receiver_hwnd(self, h):
        """그 창이 통장(받는 캐릭터) 창인지 — 받는창위치.txt 자리(±25)에 있는 창"""
        if not h or sys.platform != "win32":
            return False
        try:
            pos = tuple(int(v) for v in open(os.path.join(BASE_DIR, "받는창위치.txt"),
                                             encoding="utf-8").read().strip().split(","))[:2]
            r = self._win_rect(h)
            return bool(r) and abs(r[0] - pos[0]) <= 25 and abs(r[1] - pos[1]) <= 25
        except Exception:
            return False

    def _root_at(self, x, y):
        try:
            import ctypes
            import ctypes.wintypes as wt
            u = ctypes.windll.user32
            u.WindowFromPoint.restype = wt.HWND
            h = u.WindowFromPoint(wt.POINT(int(x), int(y)))
            return u.GetAncestor(h, 2) if h else None      # GA_ROOT
        except Exception:
            return None

    def _ensure_prev_closed(self):
        """지난 계정 게임 창(hwnd)이 안 꺼지고 남아 있으면 끄기 (창 3개 뜨는 것 방지)
        ESC(거래창·팝업 닫기) → 창 닫기 + 종료 확인 → 그래도 안 꺼지면 그 창 프로그램만 강제 종료"""
        h = getattr(self, "_client_hwnd", None)
        if not h or sys.platform != "win32":
            return
        try:
            import ctypes
            import ctypes.wintypes as wt
            u = ctypes.windll.user32
            if not u.IsWindow(h):
                return
            if self._is_receiver_hwnd(h):
                self._client_hwnd = None
                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + "🛡 끄려던 창이 통장 창 자리 → 안 끔\n")
                return
            path = os.path.join(BASE_DIR, "실행기록.txt")

            def _log(m):
                try:
                    with open(path, "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + m + "\n")
                except Exception:
                    pass
            _log("🧹 지난 계정 게임 창이 아직 켜져 있음 → 끄기")
            q = imread_gray(img_path("마_게임종료문구.png")) if img_exists("마_게임종료문구.png") else None
            for _try in range(2):
                if self.stop_flag.is_set():
                    return
                try:
                    u.ShowWindow(h, 9)
                    u.SetForegroundWindow(h)
                except Exception:
                    pass
                time.sleep(0.4)
                for _ in range(2):
                    self._tap(keyboard.Key.esc)          # 거래창·팝업 닫기
                    time.sleep(0.5)
                u.PostMessageW(h, 0x0010, 0, 0)          # 창 닫기 (WM_CLOSE)
                end = time.perf_counter() + 8
                while time.perf_counter() < end and u.IsWindow(h) and not self.stop_flag.is_set():
                    if q is not None:
                        qx, qy, _q = find_on_screen(q, 0.85)
                        if qx is not None:
                            self._click(qx + 88, qy + 80, 1)   # '게임을 종료하시겠습니까?' 확인
                            time.sleep(1.0)
                    time.sleep(0.4)
                if not u.IsWindow(h):
                    _log("🧹 지난 계정 창 꺼짐")
                    return
            # 그래도 남아 있음 → 그 창의 프로그램만 강제 종료 (받는 창·본캐 창과 같은 프로그램이면 안 함)
            pid = wt.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            others = set()
            for oh in self._list_lineage_hwnds():
                if oh != h:
                    op = wt.DWORD()
                    u.GetWindowThreadProcessId(oh, ctypes.byref(op))
                    others.add(op.value)
            if pid.value and pid.value not in others:
                hp = ctypes.windll.kernel32.OpenProcess(0x0001, False, pid.value)   # PROCESS_TERMINATE
                if hp:
                    ctypes.windll.kernel32.TerminateProcess(hp, 0)
                    ctypes.windll.kernel32.CloseHandle(hp)
                    time.sleep(3)
                    _log("🧹 지난 계정 창 강제 종료")
                    return
            _log("🧹 지난 계정 창을 못 끔 (다른 창과 같은 프로그램) → 그대로 진행")
        except Exception:
            pass

    def _client_alive(self):
        """기억해 둔 이번 계정 게임 창(hwnd)이 아직 살아 있는지"""
        h = getattr(self, "_client_hwnd", None)
        if not h or sys.platform != "win32":
            return True
        try:
            import ctypes
            return bool(ctypes.windll.user32.IsWindow(h))
        except Exception:
            return True

    def _waiting_new_window(self, rect=None):
        """Windows에서 접속 직전 창 목록을 기억해 뒀는데 새 창을 아직 못 잡은 상태인지
        (이때는 화면에서 아무 창이나 찾으면 본캐 '악몽' 창을 잘못 누르게 됨)"""
        return sys.platform == "win32" and getattr(self, "_pre_hwnds", None) is not None \
            and not getattr(self, "_client_hwnd", None) and rect is None

    def _list_lineage_hwnds(self):
        if sys.platform != "win32":
            return set()
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            out = set()

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def cb(h, _l):
                n = u.GetWindowTextLengthW(h)
                if n:
                    b = ctypes.create_unicode_buffer(n + 1)
                    u.GetWindowTextW(h, b, n + 1)
                    if b.value.strip().startswith("리니지M") and "접속기" not in b.value:
                        cb_ = ctypes.create_unicode_buffer(64)
                        u.GetClassNameW(h, cb_, 64)
                        if cb_.value not in ("#32770", "Ghost"):     # 알림창·'응답 없음' 대신 그려진 창은 빼고
                            out.add(h)
                return True
            u.EnumWindows(cb, 0)
            return out
        except Exception:
            return set()

    def _b_window_rects(self):
        """받는 캐릭터 창 위치들: 이번 새 창·본캐('악몽')를 뺀, 화면에 떠 있는 리니지M 창"""
        if sys.platform != "win32":
            return []
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            me = {getattr(self, "_new_client_hwnd", None), getattr(self, "_client_hwnd", None)}
            out = []
            for h in self._list_lineage_hwnds():
                if h in me or not u.IsWindowVisible(h) or u.IsIconic(h):
                    continue
                n = u.GetWindowTextLengthW(h)
                b = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(h, b, n + 1)
                if "악몽" in b.value:
                    continue
                r = wintypes.RECT()
                if u.GetWindowRect(h, ctypes.byref(r)) and r.right - r.left > 300 and r.bottom - r.top > 200:
                    out.append((r.left, r.top, r.right, r.bottom))
            return out
        except Exception:
            return []

    def _work_bottom(self, x, y):
        """그 모니터에서 작업표시줄을 뺀 화면의 아래쪽 끝 (윈도우만)"""
        if sys.platform != "win32":
            return None
        try:
            import ctypes
            from ctypes import wintypes

            class MI(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                            ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
            u = ctypes.windll.user32
            hm = u.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2)
            mi = MI()
            mi.cbSize = ctypes.sizeof(MI)
            if hm and u.GetMonitorInfoW(hm, ctypes.byref(mi)):
                return int(mi.rcWork.bottom)
        except Exception:
            pass
        return None

    def _launcher_rect(self):
        """접속기 창 위치 (회원가입 버튼 자리에 있는 창) / 못 찾으면 접속기 기준 위치로 어림"""
        off = getattr(self, "_launch_off", None)
        if not off:
            return None
        ox, oy = off
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                u = ctypes.windll.user32
                h = u.WindowFromPoint(wintypes.POINT(ox + 141, oy + 437))
                h = u.GetAncestor(h, 2) if h else 0          # GA_ROOT
                me = getattr(self, "_new_client_hwnd", None) or getattr(self, "_client_hwnd", None)
                if h and h != me and h not in self._list_lineage_hwnds():
                    r = wintypes.RECT()
                    if u.GetWindowRect(h, ctypes.byref(r)) and 300 < r.right - r.left < 1200:
                        return (r.left, r.top, r.right, r.bottom)
            except Exception:
                pass
        return (ox, oy, ox + 540, oy + 720)

    def _other_lineage_rects(self):
        """이번 새 창을 뺀, 화면에 떠 있는 다른 리니지M 창들의 위치 (ewfw·본캐)"""
        out = []
        if sys.platform != "win32":
            return out
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            me = getattr(self, "_new_client_hwnd", None) or getattr(self, "_client_hwnd", None)
            for h in self._list_lineage_hwnds():
                if h == me or not u.IsWindowVisible(h) or u.IsIconic(h):
                    continue
                r = wintypes.RECT()
                if u.GetWindowRect(h, ctypes.byref(r)) and r.right - r.left > 200 and r.bottom - r.top > 150:
                    out.append((r.left, r.top, r.right, r.bottom))
        except Exception:
            pass
        return out

    def _activate_new_client(self):
        """가운데 큰 게임 창을 맨 앞(활성)으로 → 첫 클릭이 '창 선택'에 먹히지 않게"""
        try:
            self._new_client_hwnd = None
            rr = self._new_client_rect()
            if rr and not getattr(self, "_new_client_hwnd", None):
                # 창 핸들을 못 얻으면 → 그 창 제목줄 빈 곳을 한 번 눌러서 활성화
                self._click(int(rr[0] + (rr[2] - rr[0]) * 0.45), int(rr[1] + 20), 1)
                time.sleep(0.3)
                return
            if rr and getattr(self, "_new_client_hwnd", None):
                import ctypes
                u = ctypes.windll.user32
                h = self._new_client_hwnd
                if u.GetForegroundWindow() != h:
                    u.ShowWindow(h, 9)              # SW_RESTORE
                    u.SetForegroundWindow(h)
                    time.sleep(0.3)
                if u.GetForegroundWindow() != h:     # 윈도우가 막으면 → 제목줄 클릭으로
                    self._click(int(rr[0] + (rr[2] - rr[0]) * 0.45), int(rr[1] + 20), 1)
                    time.sleep(0.3)
        except Exception:
            pass

    def _window_rect_at(self, x, y):
        """그 좌표에 있는 최상위 창의 화면 영역 (왼, 위, 오른, 아래)"""
        if sys.platform != "win32":
            return None
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            u.WindowFromPoint.restype = wintypes.HWND
            h = u.WindowFromPoint(wintypes.POINT(int(x), int(y)))
            if not h:
                return None
            h = u.GetAncestor(h, 2)          # GA_ROOT
            r = wintypes.RECT()
            u.GetWindowRect(h, ctypes.byref(r))
            if r.right - r.left < 200 or r.bottom - r.top < 150:
                return None
            return (r.left, r.top, r.right, r.bottom)
        except Exception:
            return None

    def _paste_text(self, text):
        """한글 등 키보드로 바로 못 치는 글자 → 클립보드에 넣고 Ctrl+V"""
        u = ctypes.windll.user32
        k = ctypes.windll.kernel32
        k.GlobalAlloc.restype = ctypes.c_void_p
        k.GlobalLock.restype = ctypes.c_void_p
        k.GlobalLock.argtypes = [ctypes.c_void_p]
        k.GlobalUnlock.argtypes = [ctypes.c_void_p]
        u.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        data = (text + "\0").encode("utf-16-le")
        for _ in range(10):
            if u.OpenClipboard(None):
                break
            time.sleep(0.05)
        try:
            u.EmptyClipboard()
            h = k.GlobalAlloc(0x0002, len(data))
            p = k.GlobalLock(h)
            ctypes.memmove(p, data, len(data))
            k.GlobalUnlock(h)
            u.SetClipboardData(13, h)          # CF_UNICODETEXT
        finally:
            u.CloseClipboard()
        time.sleep(0.1)
        self._tap(keyboard.Key.ctrl, keyboard.KeyCode.from_vk(0x56))   # Ctrl+V
        time.sleep(0.2)

    def _ime_english(self):
        """지금 입력칸의 한/영을 '영문 · 반자'로 강제 (한글·전자로 바뀌어 아이디가 잘못 쳐지는 것 방지)"""
        if sys.platform != "win32":
            return
        try:
            import ctypes.wintypes as wt
            u = ctypes.windll.user32

            class GUITHREADINFO(ctypes.Structure):
                _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hwndActive", wt.HWND),
                            ("hwndFocus", wt.HWND), ("hwndCapture", wt.HWND), ("hwndMenuOwner", wt.HWND),
                            ("hwndMoveSize", wt.HWND), ("hwndCaret", wt.HWND), ("rcCaret", wt.RECT)]
            gi = GUITHREADINFO()
            gi.cbSize = ctypes.sizeof(GUITHREADINFO)
            fg = u.GetForegroundWindow()
            tid = u.GetWindowThreadProcessId(fg, None)
            hw = fg
            if u.GetGUIThreadInfo(tid, ctypes.byref(gi)) and gi.hwndFocus:
                hw = gi.hwndFocus
            imm = ctypes.windll.imm32
            imm.ImmGetDefaultIMEWnd.restype = wt.HWND
            ime = imm.ImmGetDefaultIMEWnd(hw)
            if ime:
                u.SendMessageW(ime, 0x0283, 0x0002, 0)   # WM_IME_CONTROL, IMC_SETCONVERSIONMODE = 영문·반자
                u.SendMessageW(ime, 0x0283, 0x0006, 0)   # IMC_SETOPENSTATUS = 한글 입력 끄기
        except Exception:
            pass

    def _type(self, text, game_keys):
        if sys.platform == "win32" and any(ord(c) > 127 for c in text):
            self._paste_text(text)               # 한글 캐릭터명
            return
        if sys.platform == "win32":
            self._ime_english()
        if not game_keys and sys.platform == "win32":
            # 접속기 아이디·비번 칸: 키를 누르지 않고 붙여넣기 → 한/영·반자/전자 상태와 상관없이 그대로 들어감
            self._paste_text(text)
            return
        if not game_keys or sys.platform != "win32":
            self.kb.type(text)
            return
        # 게임용: 가상 키코드로 한 글자씩 (한/영은 '영문' 상태여야 함)
        for ch in text:
            code = ctypes.windll.user32.VkKeyScanW(ord(ch))
            vk, shift = code & 0xFF, bool(code & 0x100)
            if shift:
                self.kb.press(keyboard.Key.shift)
            k = keyboard.KeyCode.from_vk(vk)
            self.kb.press(k)
            time.sleep(0.02)
            self.kb.release(k)
            if shift:
                self.kb.release(keyboard.Key.shift)
            time.sleep(0.03)

    def _lv1_mail_only(self, s):
        """Lv1 계정 (튜토리얼 막아 둔 동안): 시나리오2 스마트 단계에서 출석체크·우편함 규칙만 남기고,
        우편함을 닫으면 클라이언트 X → '게임을 종료하시겠습니까?' 확인 → 끝"""
        s = json.loads(json.dumps(s, ensure_ascii=False))
        s.pop("only_if", None)
        s["memo"] = "Lv1 — 출석 · 우편함만 받고 종료 (튜토리얼 막아 둠)"
        rules = s.get("always", {}).get("rules", [])
        drop_words = ("거래", "ewfw", "Pplhmlze", "지도", "지저성", "집시촌", "선택 대상", "다이아", "숫자판",
                      "상자", "주문서", "잠금", "AUTO", "소지품")
        keep = []
        for r in rules:
            m = r.get("memo", "")
            if r.get("after_rule") == "우편함 끝 → 닫기" and "메뉴판 열려 있음" not in m:
                continue            # (메뉴판 닫기는 남김 — 우편함 닫은 뒤 메뉴판이 남아 있으면 ≡가 안 보여서)
            if any(w in m for w in drop_words) and "게임을 종료" not in m:
                continue
            keep.append(r)
        close = None
        for r in rules:
            if "클라이언트 X" in r.get("memo", "") and r.get("target"):
                close = json.loads(json.dumps(r, ensure_ascii=False))
                break
        menu = next((r for r in rules if r.get("memo") == "메뉴(≡) 열기" and r.get("when")), None)
        if close and menu:
            close["memo"] = "Lv1: 우편함 끝 → 클라이언트 X (출석·우편만)"
            close["when"] = json.loads(json.dumps(menu["when"], ensure_ascii=False))     # 게임 기본 화면 (≡ 보임)
            close["unless"] = [u for u in menu.get("unless", []) if isinstance(u, dict)]
            close["after_rule"] = "우편함 끝 → 닫기"
            close["after_gap"] = 2.5
            close["cooldown"] = 4
            close["max_fires"] = 3
            keep.append(close)
        s.setdefault("always", {})["rules"] = keep
        try:
            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + f"Lv1 캐릭터 → 출석·우편함만 받고 종료 (튜토리얼 막아 둠, 규칙 {len(keep)}개)\n")
        except Exception:
            pass
        return s

    def _run_step(self, s, templates, cfg, acc):
        t = s["type"]
        if TUTORIAL_BLOCKED and cfg.get("acc_source") == "csv":
            if s.get("only_if") == "create" and getattr(self, "_create", False):
                return "lv1_block"       # 캐릭터 없음 → 새로 만들기(튜토리얼)는 막아 둠 → 이 계정은 건너뜀
            if s.get("only_if") == "lv1" and not getattr(self, "_lv80", False):
                return True              # Lv1 튜토리얼 단계는 건너뜀 (Lv1은 출석·우편만 하고 끔)
            if (t == "smart" and s.get("only_if") == "lv80" and not getattr(self, "_lv80", False)
                    and not getattr(self, "_create", False)):
                s = self._lv1_mail_only(s)       # Lv1: 시나리오2 규칙 중 출석·우편함만 + 우편함 끝나면 게임 끄기
                t = s["type"]
        if s.get("only_if") == "create" and not getattr(self, "_create", False):
            return True          # 캐릭터가 이미 있음 → 캐릭터 만들기 단계 건너뜀
        if s.get("detect_lv80") and getattr(self, "_create", False):
            # 방금 캐릭터를 만들고 입장함 → 캐릭터 선택 화면 없음 → Lv1로 진행
            self._lv80 = False
            _acc = getattr(self, "last_acc", None) or {}
            if _acc.get("id"):
                acc_update(_acc["id"], level=1, touched=True, name=_acc.get("name") or None)
            return True
        if s.get("only_if") == "lv80" and not getattr(self, "_lv80", False):
            return True          # Lv1 계정 → Lv80 전용 단계 건너뜀
        if s.get("only_if") == "lv1" and getattr(self, "_lv80", False):
            return True          # Lv80 계정 → Lv1 전용 단계 건너뜀
        if t == "hud_lv_check":
            # 게임 들어간 뒤 왼쪽 위 초상화의 레벨 숫자가 '80'인지 한 번 더 확인 (캐릭터 선택 화면 판단이 틀렸을 때 대비)
            if getattr(self, "_lv80", False) or getattr(self, "_seen80_once", False):
                return True          # 이미 Lv80으로 앎 / 애니메이션 단계에서 80을 봄 → 기다리지 않고 바로 다음
            if img_exists("규_HUD레벨80.png"):
                _t = imread_gray(img_path("규_HUD레벨80.png"))
                # 노트북은 게임 글자(UI)가 1.25배 → 레벨 숫자 그림도 키워서 찾음
                _K = float(lap_info().get("k", LAP_K)) if LAPTOP and lap_info() else 1.0
                # 1배·1.25배 둘 다 대봄 (노트북 글자 크기가 바뀌어도)
                _ts = [_t] + [cv2.resize(_t, None, fx=_k, fy=_k, interpolation=cv2.INTER_LINEAR)
                              for _k in (LAP_K, LAP_K * 0.97, LAP_K * 1.03)]
                _thr = 0.86
                _K = max(_K, LAP_K)
                _end = time.perf_counter() + min(float(s.get("timeout", 4)), 4.0)
                found = False
                while time.perf_counter() < _end and not self.stop_flag.is_set():
                    rc = self._new_client_rect()
                    if rc:
                        box = (rc[0], rc[1], rc[0] + int(80 * _K) + 6, rc[1] + int(140 * _K) + 6)
                        if any(find_best_for_window(_tt, _thr, box, None, strict=True)[0] is not None for _tt in _ts):
                            found = True
                            break
                    time.sleep(0.4)
                if found and not getattr(self, "_lv80", False):      # 80이 보일 때만 바꿈 (애니메이션 중이라 안 보일 수도 있어서)
                    self._lv80 = found
                    _acc = getattr(self, "last_acc", None) or {}
                    if _acc.get("id"):
                        _acc["_level"] = 80 if found else 1
                        acc_update(_acc["id"], level=_acc["_level"])
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + "게임 화면 레벨이 80 → Lv80으로 바꿈 (출석·우편·거래)\n")
                    except Exception:
                        pass
            return True
        if s.get("detect_lv80"):
            # 캐릭터 선택 화면에서 'Lv 80 사신' 글자가 보이면 Lv80
            self._lv80 = False
            if img_exists("s2_lv80.png"):
                _t80 = imread_gray(img_path("s2_lv80.png"))
                _t1 = imread_gray(img_path("s2_lv1.png")) if img_exists("s2_lv1.png") else None
                _end = time.perf_counter() + 6
                while time.perf_counter() < _end and not self.stop_flag.is_set():
                    # 그림은 1280x720 창에서 딴 것 → 800x450 창(0.625배)에서도 찾음
                    _ks = (1.0, 0.985, 1.015, 0.61, 0.625, 0.64)
                    s80 = max(find_on_screen(_t80 if k == 1.0 else cv2.resize(_t80, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), 0.99)[2]
                              for k in _ks)
                    s1 = max(find_on_screen(_t1 if k == 1.0 else cv2.resize(_t1, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), 0.99)[2]
                             for k in _ks) if _t1 is not None else 0.0
                    # 'Lv 80 사신' / 'Lv 1 사신' 둘 다 대보고 더 잘 맞는 쪽
                    if s80 >= 0.85 and s80 > s1 + 0.05:
                        self._lv80 = True
                        break
                    if s1 >= 0.85 and s1 > s80 + 0.05:
                        break
                    time.sleep(0.3)
            _acc = getattr(self, "last_acc", None) or {}
            if _acc.get("id"):
                _acc["_level"] = 80 if self._lv80 else 1
                acc_update(_acc["id"], level=_acc["_level"], touched=True)     # 접속 성공 → 마지막접속 시각
            try:
                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + ("Lv80 캐릭터 → 출석·우편함·거래" if self._lv80
                                                          else "Lv1 캐릭터 → 출석·튜토리얼·마무리·거래") + "\n")
            except Exception:
                pass
        if s.get("skip_if_small"):
            # 해상도 바꾸기를 건너뛸지는 ≡ 단계(첫 단계)에서 한 번만 정함
            # (1280x720을 누르는 순간 창이 바로 작아지므로, 저장 단계에서 다시 재면 '이미 작음'으로 잘못 보고 저장을 건너뜀)
            if s.get("image", "").startswith("14a_"):
                # 접속 뒤 새 게임 창이 뜰 때까지 (로딩 30초~1분, 최대 3분) 아무것도 안 누르고 기다림
                end_w = time.perf_counter() + 180
                _lf = imread_gray(img_path("s2_loginfail.png")) if img_exists("s2_loginfail.png") else None
                while self._waiting_new_window(self._new_client_rect()) and time.perf_counter() < end_w:
                    if not self._wait(1.0):
                        return True
                    if _lf is not None and time.perf_counter() > end_w - 175 and find_on_screen(_lf, 0.75)[0] is not None:
                        # 접속기에 '계정 또는 비밀번호가 맞지 않습니다' = 회원가입이 안 됨 (아이디 중복 등)
                        # → 남아 있는 가입 창/알림 닫고 새 아이디로 처음부터
                        for _k in (keyboard.Key.enter, keyboard.Key.esc):
                            self.kb.press(_k)
                            self.kb.release(_k)
                            time.sleep(0.5)
                        return "회원가입 실패 (아이디 중복 등) — 새 아이디로 다시"
                if self._waiting_new_window(self._new_client_rect()):
                    return "접속 뒤 3분 동안 새 게임 창이 안 뜸"
                self._wait(2.0)                     # 창이 막 떴을 때 바로 누르지 않음
                rc = self._new_client_rect()
                if rc:
                    self._res_skip = rc[2] - rc[0] < 1000       # 이미 1280x720 크기
                else:
                    self._res_skip = bool(getattr(self, "_small_res", False))
            if getattr(self, "_res_skip", False):
                return True
        if s.get("alt_images"):
            self._small_res = False
        if t in IMAGE_STEPS:
            if s.get("pre_wait"):
                # 앞 단계 클릭이 화면에 반영될 시간 (예: 1280x720 고른 뒤 저장 버튼이 켜질 때까지)
                if not self._wait(float(s["pre_wait"])):
                    return True
            tpl = templates[s["image"]]
            thr = s.get("threshold", 0.85)
            deadline = time.perf_counter() + s.get("timeout", 20)
            best = 0.0
            ox, oy = s.get("offset_x", 0), s.get("offset_y", 0)
            pos = s.get("pos")
            radius = s.get("radius", 120) if pos else 0
            activated_sw = False
            while not self.stop_flag.is_set():
                if self._corner():
                    return True
                rect = self._new_client_rect() if s.get("same_window") else None
                if s.get("same_window") and rect is None and self._waiting_new_window():
                    time.sleep(0.5)      # 새 게임 창이 뜰 때까지 아무것도 안 누름
                    continue
                if s.get("activate_first") and not activated_sw:
                    # 새 게임 창을 먼저 앞으로 (비활성 창은 제목줄 ≡가 흐려서 잘 안 잡힘)
                    activated_sw = True
                    self._new_client_hwnd = None
                    rr = self._new_client_rect()
                    if getattr(self, "_new_client_hwnd", None):
                        self._activate_new_client()
                    elif self._waiting_new_window():
                        activated_sw = False
                        time.sleep(0.5)
                        continue
                    else:
                        rr = self._client_rect_from_screen() or rr
                        if rr:
                            self._click(int(rr[0] + (rr[2] - rr[0]) * 0.45), int(rr[1] + 20), 1)   # 제목줄 빈 곳
                    self._wait(0.5)
                    continue
                if rect:
                    rect = (rect[0] - 10, rect[1] - 10, rect[2] + 10, rect[3] + 10)
                if s.get("same_window"):
                    # 같은 그림이 여러 창에 있으면 → 새 게임 창 안에 있는 것만 (창 안이라 기준 조금 낮춤)
                    thr_sw = min(thr, 0.72)
                    x, y, score = find_best_for_window(tpl, thr_sw, rect, getattr(self, "last_click", None),
                                                       strict=rect is not None)
                    if x is None and not self._waiting_new_window(rect):
                        # Windows가 알려준 창 위치가 어긋났을 때 → 화면에서 직접 찾은 창으로 한 번 더
                        r2 = self._client_rect_from_screen(near=rect) if rect else self._client_rect_from_screen()
                        if r2:
                            r2 = (r2[0] - 10, r2[1] - 10, r2[2] + 10, r2[3] + 10)
                            x, y, score = find_best_for_window(tpl, thr_sw, r2, None, strict=True)
                        if x is None and time.perf_counter() - getattr(self, "_rect_log_t", 0) > 10:
                            self._rect_log_t = time.perf_counter()
                            try:
                                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                    f.write(time.strftime("%H:%M:%S") + f" [{s.get('image')}] 새 게임 창: Windows={rect} 화면={r2} 최고점수={score:.2f}\n")
                            except Exception:
                                pass
                elif radius > 0:
                    # 크로스체크: 녹화 좌표 주변에서만 이미지 확인
                    x, y, score = find_near(tpl, thr, pos[0] - ox, pos[1] - oy, radius)
                else:
                    x, y, score = find_on_screen(tpl, thr)
                    if x is None and s.get("scales"):
                        # 게임 창 크기를 바꿔도 찾도록 여러 크기로
                        for kk in s["scales"]:
                            if kk == 1.0:
                                continue
                            tk = cv2.resize(tpl, None, fx=kk, fy=kk)
                            x, y, sc_ = find_on_screen(tk, thr)
                            score = max(score, sc_)
                            if x is not None:
                                break
                best = max(best, score)
                if x is None and s.get("alt_images"):
                    # 큰 글자가 없으면 작은 글자(이미 1280x720)도 찾아봄
                    for an in s["alt_images"]:
                        at_ = imread_gray(img_path(an)) if img_exists(an) else None
                        if at_ is None:
                            continue
                        for kk in (1.0, 0.97, 1.03, 0.94, 1.06, 1.12, 1.18, 1.25, 1.32):
                            tt = at_ if kk == 1.0 else cv2.resize(at_, None, fx=kk, fy=kk)
                            ax, ay, asc = find_on_screen(tt, 0.65)
                            if ax is not None:
                                x, y = ax - s.get("offset_x", 0), ay - s.get("offset_y", 0)
                                # 원래 크기(1280x720 창)일 때만 해상도 바꾸기 건너뜀
                                # 크게 맞았으면(창이 큼) → 해상도 1280x720으로 바꿔야 함
                                self._small_res = 0.93 <= kk <= 1.07
                                break
                        if x is not None:
                            break
                if x is None and s.get("alt_images"):
                    # 그래도 글자를 못 찾으면: '화면을 터치해 주세요'는 아무 데나 눌러도 됨
                    # → 60초 지나면 가운데 큰 게임 창의 가운데를 4초 간격으로 3번 누르고 다음 단계로
                    waited = time.perf_counter() - (deadline - s.get("timeout", 20))
                    rc = self._new_client_rect() if waited > 45 else None
                    if rc:
                        for _n in range(3):
                            self._click(int((rc[0] + rc[2]) / 2), int(rc[1] + (rc[3] - rc[1]) * 0.2), 1)
                            if not self._wait(4.0):
                                return True
                        return True
                if x is not None:
                    if t == "wait_img":
                        return True
                    if not self._wait(0.2):
                        return True
                    if s.get("activate"):
                        self._activate_new_client()
                    if s.get("image") in LAUNCHER_REF:
                        rx, ry = LAUNCHER_REF[s["image"]]
                        self._launch_off = (int(x - rx), int(y - ry))       # 접속기가 옮겨진 만큼
                    try:
                        with mss.mss() as _sc:
                            _raw = np.array(_sc.grab(_sc.monitors[0]))
                        self._auto_shot(_raw, s.get("memo") or s.get("image", ""), full=True)
                    except Exception:
                        pass
                    self._click(x + s.get("offset_x", 0), y + s.get("offset_y", 0), s.get("clicks", 1))
                    if s.get("close_panel_after"):
                        # 저장 뒤에도 설정판이 남아 있으면 → 3초 뒤 저장 한 번 더 → 그래도 남아 있으면 취소로 닫기
                        # (이미 1280x720이면 저장이 회색이라 안 닫힘)
                        cancel_t = imread_gray(img_path("s1_해상도취소.png")) if img_exists("s1_해상도취소.png") else None
                        closed = cancel_t is None
                        for _try in range(2):
                            end_ = time.perf_counter() + 3.0
                            while time.perf_counter() < end_ and not self.stop_flag.is_set():
                                if find_on_screen(cancel_t, 0.9)[0] is None:
                                    closed = True       # 판이 닫힘 = 저장 성공 → 바로 다음 단계로
                                    break
                                time.sleep(0.3)
                            if closed:
                                break
                            if _try == 0:
                                self._click(x + s.get("offset_x", 0), y + s.get("offset_y", 0), 1)
                        if not closed:
                            self._close_res_panel()
                    if s.get("reclick_gap"):
                        # 한 번에 안 먹는 경우 대비 → 화면 위쪽 20% 지점을 한 번 더 (빈 곳이라 다음 화면에서 눌러도 안전)
                        # (같은 자리를 또 누르면 다음 화면의 요정 같은 클래스가 눌릴 수 있음)
                        if not self._wait(float(s["reclick_gap"])):
                            return True
                        rc = self._new_client_rect()
                        if rc:
                            self._click(int((rc[0] + rc[2]) / 2), int(rc[1] + (rc[3] - rc[1]) * 0.2), 1)
                    return True
                if time.perf_counter() > deadline:
                    if pos and s.get("fallback") and t != "wait_img" and best >= 0.6:
                        # 그 자리가 꽤 비슷함 → 녹화 좌표로 클릭
                        self._click(pos[0], pos[1], s.get("clicks", 1))
                        return True
                    if t == "click_if":
                        return True
                    where = f"녹화 위치 ±{radius}px 안에서 " if radius > 0 else ""
                    return f"'{s.get('memo') or s['image']}' 을(를) {where}{s.get('timeout', 20)}초 안에 못 찾음 " \
                           f"(최고 일치도 {best:.2f})"
                time.sleep(0.1 if radius > 0 else 0.25)
            return True
        if t == "check_error":
            return self._check_error(s, templates)
        if t == "watch":
            return self._run_watch(s, templates)
        if t == "smart":
            if getattr(self, "_place_failed", False):
                # 노트북: 아까 창을 못 옮겼으면(가운데에 떠서 Pp 창을 가림) → 규칙 시작 전에 한 번 더 왼쪽 아래로
                def _lgp(m):
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + m + "\n")
                    except Exception:
                        pass
                self._place_failed = not self._place_new_client(_lgp)
            # 이 계정 게임 글자 크기(왼쪽 위 80으로 잰 것)가 '노트북용/데스크탑용' 설정과 다르면 → 이번 규칙만 맞는 쪽 그림으로
            _uk = getattr(self, "_ui80_k", None)
            _prev_lap = LAPTOP
            if _uk and lap_info():
                _K = float(lap_info().get("k", LAP_K))
                _want = abs(_uk - _K) < abs(_uk - 1.0)
                if _want != LAPTOP:
                    _base = next((st for st in self.steps if st.get("type") == "smart"
                                  and st.get("memo") == s.get("memo")), None)
                    if _base is not None:
                        _recv = dict(lap_info().get("recv") or {})
                        _was_lap = LAPTOP
                        set_laptop(_want)
                        if _want:
                            s = lap_transform_steps([_base])[0]
                        elif _was_lap:
                            # 노트북인데 게임 글자가 1배 → 화면 그림·자리는 데스크탑 것, 통장(받는 캐릭터)만 노트북 설정
                            s = lap_transform_steps([_base], geom=False)[0]
                        else:
                            s = json.loads(json.dumps(_base))
                        templates = dict(templates)
                        for _, _f, _ in step_images(s):
                            if _f and img_exists(_f):
                                templates[_f] = imread_gray(img_path(_f))
                        if not _want and _was_lap:
                            for _f in (_recv.get("images") or []):        # 통장 이름(게임 속 글자)은 크기 안 바뀜
                                _q = os.path.join(IMG_DIR_LAP, _f)
                                if os.path.isfile(_q):
                                    templates[_f] = imread_gray(_q)
                            _ai = _recv.get("also_img")
                            _q = os.path.join(IMG_DIR_LAP, _ai) if _ai else ""
                            if _q and os.path.isfile(_q):                # 선택 대상 칸 이름(화면 글자) → 1배로 줄임
                                _t = imread_gray(_q)
                                templates[_ai] = cv2.resize(_t, None, fx=1 / _K, fy=1 / _K, interpolation=cv2.INTER_AREA)
                        try:
                            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                f.write(time.strftime("%H:%M:%S ") + f"🔁 게임 글자 {_uk:.2f}배 → 이번 계정은 "
                                        + ("노트북용" if _want else "데스크탑용") + " 그림으로 규칙 진행\n")
                        except Exception:
                            pass
            try:
                return self._run_smart(s, templates)
            finally:
                set_laptop(_prev_lap)
        if t == "touch_new":
            def _lg2(m):
                try:
                    with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + m + "\n")
                except Exception:
                    pass
            return self._touch_new(s, _lg2)
        if t == "place_client":
            # 해상도 바꾼 뒤: 설정판이 남아 있으면 닫고 → 새 창을 모니터 위쪽 가운데로
            def _lg(m):
                try:
                    with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + m + "\n")
                except Exception:
                    pass
            self._close_res_panel()
            ok = self._place_new_client(_lg)
            for _k in range(3):
                # 노트북: 해상도 바꾼 직후엔 창이 아직 움직이는 중이라 못 옮길 때가 있음 → 2초 뒤 다시
                if ok or not self._wait(2.0):
                    break
                ok = self._place_new_client(_lg)
            self._place_failed = not ok
            return True
        if t == "clear":
            self._clear_field(s.get("count", 30))
            return True
        if t == "click_pos" and s.get("until_hud"):
            # 입장 애니메이션 넘기기: 게임 화면(오른쪽 아래 소지품 버튼)이 보일 때까지 1.5초마다 클릭
            # (애니메이션이 늦게 떠도 / 한 번에 안 넘어가도 OK, 이미 게임 화면이면 안 누름)
            _hud = imread_gray(img_path("마_소지품버튼.png")) if img_exists("마_소지품버튼.png") else None
            # 왼쪽 위 초상화의 레벨 '80'이 보이면 = 애니메이션 없음(또는 끝남) → 안 누름
            _K8 = float(lap_info().get("k", LAP_K)) if LAPTOP and lap_info() else 1.0
            _t80 = imread_gray(img_path("규_HUD레벨80.png")) if img_exists("규_HUD레벨80.png") else None
            # 노트북 글자 크기가 1배/1.25배 어느 쪽이든 찾게 둘 다 대봄
            _ks80 = sorted({1.0, 0.97, 1.03, LAP_K, LAP_K * 0.97, LAP_K * 1.03, _K8, _K8 * 0.97, _K8 * 1.03})
            _t80s = [] if _t80 is None else [
                _t80 if _k == 1.0 else cv2.resize(_t80, None, fx=_k, fy=_k, interpolation=cv2.INTER_LINEAR)
                for _k in _ks80]
            _thr80 = 0.86
            self._ui80_k = None
            self._seen80_once = False
            _end = time.perf_counter() + float(s.get("timeout", 25))
            _n = 0
            _seen_hud = 0
            _seen80 = 0
            _why = ""
            while time.perf_counter() < _end and not self.stop_flag.is_set():
                rc = self._new_client_rect()
                if not rc:
                    time.sleep(0.5)
                    continue
                _box = (rc[0], rc[1], rc[0] + int(100 * max(_K8, 1.0)) + 6, rc[1] + int(150 * max(_K8, 1.0)) + 6)
                _sc80 = [find_best_for_window(_tt, 0.5, _box, None, strict=True)[2] for _tt in _t80s]
                if _sc80 and max(_sc80) >= _thr80:
                    self._seen80_once = True
                    _seen80 += 1
                    if _seen80 >= 2:         # 두 번 연속 보이면 확실 → 애니메이션 클릭 안 함
                        _why = "왼쪽 위 80 보임"
                        break
                    time.sleep(0.3)
                    continue
                _seen80 = 0
                if _hud is not None and find_best_for_window(_hud, 0.95, rc, None, strict=True)[0] is not None:
                    # 게임 화면이 잠깐 보였다가 애니메이션이 시작될 수 있음 → 4초 동안 계속 보여야 끝
                    if not _seen_hud:
                        _seen_hud = time.perf_counter()
                    elif time.perf_counter() - _seen_hud >= float(s.get("stable", 4.0)):
                        break
                    time.sleep(0.4)
                    continue
                _seen_hud = 0
                if _n >= int(s.get("max_clicks", 8)):
                    time.sleep(0.5)
                    continue
                # 가운데 말고 게임 화면 맨 왼쪽 위 구석을 눌러서 넘김 → 캐릭터가 안 움직임
                _cx0, _cy0 = rc[0] + 8, rc[1] + 31          # 게임 화면(테두리·제목줄 뺀 곳) 왼쪽 위
                _hh = getattr(self, "_new_client_hwnd", None)
                if _hh and sys.platform == "win32":
                    try:
                        import ctypes
                        from ctypes import wintypes
                        _pt = wintypes.POINT(0, 0)
                        if ctypes.windll.user32.ClientToScreen(_hh, ctypes.byref(_pt)) and \
                                rc[0] <= _pt.x <= rc[0] + 40 and rc[1] <= _pt.y <= rc[1] + 60:
                            _cx0, _cy0 = _pt.x, _pt.y
                    except Exception:
                        pass
                self._click(int(_cx0 + 4), int(_cy0 + 4), 1)
                _n += 1
                self._wait(1.5)
            # 게임 글자 크기는 왼쪽 위 80 숫자가 아니라 오른쪽 위 ≡ 버튼으로 판단 (80은 글자가 커져도 크기가 그대로인 PC가 있음)
            #  PC 그림·노트북 그림을 둘 다 대보고 한쪽만 확실히 맞을 때만 정함, 애매하면 설정 그대로
            self._ui80_k = None
            try:
                _rc8 = self._new_client_rect()
                _pc8 = os.path.join(IMG_DIR, "마_메뉴버튼.png")
                _lp8 = os.path.join(IMG_DIR_LAP, "마_메뉴버튼.png")
                if _rc8 is not None and os.path.isfile(_pc8) and os.path.isfile(_lp8):
                    _bx8 = (_rc8[2] - 220, _rc8[1], _rc8[2], _rc8[1] + 130)
                    _s_pc = find_best_for_window(imread_gray(_pc8), 0.5, _bx8, None, strict=True)[2]
                    _s_lp = find_best_for_window(imread_gray(_lp8), 0.5, _bx8, None, strict=True)[2]
                    if max(_s_pc, _s_lp) >= 0.85 and abs(_s_pc - _s_lp) >= 0.08:
                        self._ui80_k = LAP_K if _s_lp > _s_pc else 1.0
            except Exception:
                pass
            try:
                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + f"입장 애니메이션 넘기기 (맨 왼쪽 위 구석 클릭): {_n}번 클릭 → "
                            + (_why or ("게임 화면 4초 유지 확인" if _seen_hud else "시간 다 됨 (다음으로)"))
                            + (f" · 게임 글자 {self._ui80_k:.2f}배" if getattr(self, "_ui80_k", None) else "") + "\n")
            except Exception:
                pass
            return True
        if t == "click_pos":
            if s.get("rel"):
                # 게임 창 기준 위치 (창이 어디에 떠도 같은 곳) — 창을 못 찾으면 원래 좌표
                rc = self._new_client_rect()
                if rc:
                    self._click(int(rc[0] + (rc[2] - rc[0]) * s["rel"][0]),
                                int(rc[1] + (rc[3] - rc[1]) * s["rel"][1]), s.get("clicks", 1))
                    return True
                if not s.get("x") and not s.get("y"):
                    return True        # 게임 창을 못 찾음 + 대신 누를 좌표도 없음 → 그냥 넘어감 (화면 구석 클릭 방지)
            if pos_missing(s):
                return f"'{s.get('memo')}' 좌표가 없습니다 (F4로 지정)"
            dx, dy = getattr(self, "_launch_off", (0, 0)) if s.get("launcher_rel") else (0, 0)
            if s.get("snap_before"):
                self._ensure_prev_closed()                             # 지난 계정 창이 아직 남아 있으면 확실히 끄기
                self._pre_hwnds = self._list_lineage_hwnds()          # 접속 전 이미 떠 있던 창들 기억
                self._client_hwnd = None
            self._click(int(s["x"]) + dx, int(s["y"]) + dy, s.get("clicks", 1))
            return True
        if t == "type_id":
            self._type(acc["id"], cfg["game_keys"])
        elif t == "type_pw":
            self._type(acc["pw"], cfg["game_keys"])
        elif t == "type_name":
            self._type(acc["name"], cfg["game_keys"])
        elif t == "type_text":
            self._type(s.get("text", ""), cfg["game_keys"])
        elif t == "key":
            keys = parse_key_combo(s["key"])
            for k in keys:
                self.kb.press(k)
                time.sleep(0.03)
            for k in reversed(keys):
                self.kb.release(k)
                time.sleep(0.03)
        elif t == "sleep":
            self._wait(s.get("seconds", 1))
        return True

    def _tap(self, *keys):
        for k in keys:
            self.kb.press(k)
            time.sleep(0.02)
        for k in reversed(keys):
            self.kb.release(k)
            time.sleep(0.02)

    def _clear_field(self, count):
        """칸에 남은 기록 전체 삭제: 전체선택+삭제 후, 끝으로 가서 백스페이스 / 앞으로 가서 Delete"""
        K = keyboard.Key
        self._tap(K.ctrl_l, keyboard.KeyCode.from_vk(0x41) if sys.platform == "win32"
                  else keyboard.KeyCode.from_char("a"))
        self._tap(K.delete)
        self._tap(K.end)
        for _ in range(count):
            if self.stop_flag.is_set():
                return
            self._tap(K.backspace)
        self._tap(K.home)
        for _ in range(4):
            self._tap(K.delete)

    @staticmethod
    def _match(sp, tpl, frame):
        """한 번 찍은 화면(frame)에서 찾기. 찾으면 (x, y) = 이미지 중심, 못 찾으면 None"""
        if sp.get("win") == "B" and len(frame) > 3 and frame[3].get("getB"):
            # 두 번째 창(받는 캐릭터): 게임 창(A) 바깥 화면에서 찾기
            extra = frame[3]
            if "B" not in extra:
                extra["B"] = extra["getB"]()
            frame = extra["B"]
        gray, left, top = frame[0], frame[1], frame[2]
        if sp.get("color") and len(frame) > 3:
            # 색까지 비교 (AUTO 켜짐/꺼짐처럼 모양은 같고 색만 다른 것)
            ctpl = load_color_tpl(sp.get("image", ""))
            if ctpl is not None:
                extra = frame[3]
                if "bgr" not in extra:
                    extra["bgr"] = np.ascontiguousarray(extra["raw"][:, :, :3])
                gray, tpl = extra["bgr"], ctpl
        if sp.get("blue_text") and len(frame) > 3:
            # 하늘색 이름 글자(ewfw)만 뽑아서 비교 → 뒤 배경(건물·풀)이 달라도 찾음
            ctpl = load_color_tpl(sp.get("image", ""))
            if ctpl is not None:
                extra = frame[3]
                if "bluemask" not in extra:
                    extra["bluemask"] = _blue_text_mask(np.ascontiguousarray(extra["raw"][:, :, :3]))
                gray, tpl = extra["bluemask"], _blue_text_mask(ctpl)
        H, W = gray.shape[:2]
        h, w = tpl.shape[:2]
        x0, y0, x1, y1 = 0, 0, W, H
        if sp.get("pos") and sp.get("radius", 0) > 0:
            cx, cy = sp["pos"][0] - left, sp["pos"][1] - top
            r = sp["radius"]
            x0, y0 = max(0, int(cx - w // 2 - r)), max(0, int(cy - h // 2 - r))
            x1, y1 = min(W, int(cx + w - w // 2 + r)), min(H, int(cy + h - h // 2 + r))
        if sp.get("area") and len(frame) > 3 and frame[3].get("scene_org") is not None:
            # 게임 창 안의 정해진 부분에서만 찾기 (장면 사진 좌표 기준)
            ox, oy = frame[3]["scene_org"]
            ax0, ay0, ax1, ay1 = sp["area"]
            x0, y0 = max(x0, ax0 + ox), max(y0, ay0 + oy)
            x1, y1 = min(x1, ax1 + ox), min(y1, ay1 + oy)
        if x1 - x0 < w or y1 - y0 < h:
            return None
        if sp.get("mask") and len(frame) > 3 and frame[3].get("scene_org") is not None:
            # 찾지 않을 부분(예: 채팅 글자 칸)을 지우고 찾기
            ox, oy = frame[3]["scene_org"]
            gray = gray.copy()
            for mx0, my0, mx1, my1 in sp["mask"]:
                gray[max(0, my0 + oy):max(0, my1 + oy), max(0, mx0 + ox):max(0, mx1 + ox)] = 0
        if sp.get("scales"):
            # 크기가 바뀐 창 대비: 여러 배율로 찾아서 가장 잘 맞는 것
            best = None
            for sc in sp["scales"]:
                t2 = tpl if sc == 1 else cv2.resize(tpl, None, fx=sc, fy=sc,
                                                      interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_LINEAR)
                h2, w2 = t2.shape[:2]
                if x1 - x0 < w2 or y1 - y0 < h2:
                    continue
                r2 = cv2.matchTemplate(gray[y0:y1, x0:x1], t2, cv2.TM_CCOEFF_NORMED)
                _, mv2, _, lc2 = cv2.minMaxLoc(r2)
                if best is None or mv2 > best[0]:
                    best = (mv2, lc2, h2, w2)
            if best is None or best[0] < sp.get("threshold", 0.8):
                return None
            _, loc, h, w = best
            if sp.get("min_bright"):
                g0 = gray[y0 + loc[1]:y0 + loc[1] + h, x0 + loc[0]:x0 + loc[0] + w]
                if float(g0.mean()) < float(sp["min_bright"]):
                    return None
            return left + x0 + loc[0] + w // 2, top + y0 + loc[1] + h // 2
        res = cv2.matchTemplate(gray[y0:y1, x0:x1], tpl, cv2.TM_CCOEFF_NORMED)
        _, maxv, _, loc = cv2.minMaxLoc(res)
        if maxv < sp.get("threshold", 0.8) and EXTRA_SCALES and sp.get("image") in EXTRA_SCALE_IMAGES and not (
                sp.get("tint") or sp.get("min_bright") or sp.get("color") or sp.get("blue_text") or sp.get("win") == "B"):
            # 노트북용: 크게 나온 화면(메뉴판 등) → 1.25배 그림으로 다시 (위치가 달라지니 '찾는 부분' 제한 없이)
            fx0, fy0, fx1, fy1 = 0, 0, W, H
            if sp.get("pos") and sp.get("radius", 0) > 0:
                fx0, fy0, fx1, fy1 = x0, y0, x1, y1
            for sc in EXTRA_SCALES:
                t2 = cv2.resize(tpl, None, fx=sc, fy=sc, interpolation=cv2.INTER_LINEAR)
                h2, w2 = t2.shape[:2]
                if fx1 - fx0 < w2 or fy1 - fy0 < h2:
                    continue
                r2 = cv2.matchTemplate(gray[fy0:fy1, fx0:fx1], t2, cv2.TM_CCOEFF_NORMED)
                _, mv2, _, lc2 = cv2.minMaxLoc(r2)
                if mv2 >= sp.get("threshold", 0.8):
                    return left + fx0 + lc2[0] + w2 // 2, top + fy0 + lc2[1] + h2 // 2
        if maxv >= sp.get("threshold", 0.8) and sp.get("min_bright"):
            # 버튼이 켜져 있는지 (밝기) — 꺼진 버튼은 모양이 같아도 어두움
            bx, by = x0 + loc[0], y0 + loc[1]
            g0 = frame[0][by:by + h, bx:bx + w]
            if float(g0.mean()) < float(sp["min_bright"]):
                return None
        if maxv >= sp.get("threshold", 0.8):
            tint = sp.get("tint")
            if tint and len(frame) > 3:
                # 찾은 자리의 밝은 부분이 주황색인지 (AUTO 켜짐) / 회색인지 (꺼짐)
                bx, by = x0 + loc[0], y0 + loc[1]
                box = frame[3]["raw"][by:by + h, bx:bx + w, :3].reshape(-1, 3).astype(np.int32)
                lum = box.sum(1)
                bright = box[lum >= np.percentile(lum, 80)]
                orange = float((bright[:, 2] - bright[:, 0]).mean()) >= float(sp.get("tint_cut", 55))
                if (tint == "orange") != orange:
                    return None
            if sp.get("red_area") and len(frame) > 3:
                # 아이콘 옆 빨간 점(알림) 있는지 확인: [x0, y0, x1, y1, 있어야함(True/False)]
                rx0, ry0, rx1, ry1, want = sp["red_area"][:5]
                soft = len(sp["red_area"]) > 5
                mx, my = x0 + loc[0] + w // 2, y0 + loc[1] + h // 2
                raw_ = frame[3]["raw"]
                reg = raw_[max(0, my + ry0):max(0, my + ry1), max(0, mx + rx0):max(0, mx + rx1), :3].astype(np.int32)
                if soft:      # 어둡게 덮여도 '빨간 기운'만 보면 됨
                    red = int(((reg[:, :, 2] > 80) & (reg[:, :, 2] > reg[:, :, 1] * 1.8)
                               & (reg[:, :, 2] > reg[:, :, 0] * 1.8)).sum()) if reg.size else 0
                else:
                    red = int(((reg[:, :, 2] > 170) & (reg[:, :, 1] < 90) & (reg[:, :, 0] < 90)).sum()) if reg.size else 0
                if (red >= 6) != bool(want):
                    return None
            return left + x0 + loc[0] + w // 2, top + y0 + loc[1] + h // 2
        return None

    def _run_watch(self, s, templates):
        """규칙 반복: 화면을 한 번 찍고, 위에서부터 조건이 맞는 첫 규칙을 실행"""
        rules = [r for r in (norm_rule(r) for r in s.get("rules", [])) if rule_ready(r, templates)]
        end_tpl = templates.get(s.get("end_image", "")) if s.get("end_image") else None
        start = last_fire = time.perf_counter()
        last_used = [0.0] * len(rules)
        tries = [0] * len(rules)

        def walk_point(r):
            if r["fallback_at"]:
                return r["fallback_at"]
            if r["fallback_use_walk"] and r["when"]:
                for o in rules:
                    if o is not r and o["use_click_at"] and o["click_at"] and o["when"] \
                            and o["when"]["image"] == r["when"]["image"]:
                        return o["click_at"]
            return None
        count = 0
        max_sec = float(s.get("max_minutes", 30)) * 60
        idle = float(s.get("idle_seconds", 90))
        sct = mss.mss()
        try:
            while not self.stop_flag.is_set():
                if self._corner():
                    return True
                now = time.perf_counter()
                if now - start > max_sec:
                    return True
                mon = sct.monitors[0]
                raw = np.array(sct.grab(mon))
                frame = (cv2.cvtColor(raw, cv2.COLOR_BGRA2GRAY), mon["left"], mon["top"], {"raw": raw})
                cache = {}

                def seen(sp):
                    key = (sp["image"], tuple(sp["pos"]) if sp.get("pos") else None, sp.get("radius", 0),
                           sp.get("threshold", 0.8), bool(sp.get("color")), sp.get("tint", ""), bool(sp.get("blue_text")),
                           sp.get("win", ""), tuple(sp.get("area") or ()), sp.get("min_bright", 0),
                           tuple(sp.get("red_area") or ()), tuple(sp.get("scales") or ()),
                           str(sp.get("mask") or ""))
                    if key not in cache:
                        if sp["image"] not in templates:      # 규칙 목록에 없던 그림(같이 보여야 하는 그림 등)
                            templates[sp["image"]] = imread_gray(img_path(sp["image"])) if img_exists(sp["image"]) else None
                        if templates[sp["image"]] is None:
                            cache[key] = None
                            return None
                        cache[key] = self._match(sp, templates[sp["image"]], frame)
                    return cache[key]

                if end_tpl is not None and self._match(spec(s["end_image"], 0.85), end_tpl, frame):
                    return True
                fired = False
                for i, r in enumerate(rules):
                    if now - last_used[i] < r["cooldown"]:
                        continue
                    p = None
                    if r["when"]:
                        p = seen(r["when"])
                        if p is None:
                            continue
                    if any(seen(u) is not None for u in r["unless"]):
                        continue
                    # 할 일 정하기
                    if r["target"]:
                        t = seen(r["target"])
                        if t is None:
                            continue
                        cx, cy = t[0] + r["target"]["offset_x"], t[1] + r["target"]["offset_y"]
                    elif r["use_click_at"] and r["click_at"]:
                        cx, cy = r["click_at"]
                    elif r.get("hold_key"):
                        cx = cy = None
                    elif p is not None:
                        cx, cy = p[0] + r["when"]["offset_x"], p[1] + r["when"]["offset_y"]
                    else:
                        continue
                    # 여러 번 눌러도 진행이 안 되면 → 조금 이동했다가 다시 시도
                    wp = walk_point(r) if r["max_tries"] > 0 else None
                    if wp and tries[i] >= r["max_tries"]:
                        self.ui(lambda m=r["memo"], n=tries[i]: self.set_status(
                            f"▶ '{m}' {n}번 눌러도 안 됨 → 이동 후 다시 시도", "#fdcb6e"))
                        for _ in range(int(r["fallback_times"])):
                            self._click(int(wp[0]), int(wp[1]), 1)
                            if not self._wait(0.8):
                                return True
                        self._wait(1.0)
                        tries[i] = 0
                        last_used[i] = last_fire = time.perf_counter()
                        fired = True
                        break
                    for k in range(len(tries)):
                        if k != i:
                            tries[k] = 0      # 다른 규칙이 실행됨 = 진행됨
                    tries[i] += 1
                    if cx is not None:
                        self._click(int(cx), int(cy), r["clicks"])
                    if r.get("hold_key"):
                        keys = parse_key_combo(r["hold_key"])
                        for k in keys:
                            self.kb.press(k)
                        self._wait(float(r.get("hold_sec", 1.0)))
                        for k in reversed(keys):
                            self.kb.release(k)
                    count += 1
                    last_used[i] = last_fire = time.perf_counter()
                    el = int(last_fire - start)
                    self.ui(lambda m=r["memo"], c=count, el=el: self.set_status(
                        f"▶ 규칙 반복 {el // 60}분{el % 60:02d}초 · '{m}' (총 {c}번)  (F8 정지)", "#74b9ff"))
                    if r["finish"]:
                        return True
                    fired = True
                    self._wait(float(s.get("after_click", 0.8)))
                    break
                if not fired:
                    if now - last_fire > idle:
                        return f"규칙 반복: {int(idle)}초 동안 맞는 규칙이 없어서 멈춤 (총 {count}번 실행)"
                    time.sleep(0.15)
            return True
        finally:
            sct.close()

    def _check_error(self, s, templates):
        """성공 표시가 뜨면 True, 에러가 뜨면 'retry', 둘 다 안 뜨면 실패 문자열"""
        thr = s.get("threshold", 0.85)
        err_tpl = templates[s["image"]]
        ok_tpl = templates[s["ok_image"]]
        deadline = time.perf_counter() + s.get("timeout", 20)
        fixed_res = False

        def fos(t, thr_):
            # in_new_window: 새 게임 창 안에서만 찾음 (본캐·ewfw 창의 비슷한 그림을 안 누르게)
            if not s.get("in_new_window"):
                return find_on_screen(t, thr_)
            rc = self._new_client_rect()
            if not rc:
                return None, None, 0.0
            return find_best_for_window(t, thr_, (rc[0] - 5, rc[1] - 5, rc[2] + 5, rc[3] + 5), None, strict=True)
        while not self.stop_flag.is_set():
            if self._corner():
                return True
            too_big = None
            if s.get("max_width"):
                # 새 게임 창이 800x450보다 큼(해상도가 다른 계정) → 해상도를 800x450으로 바꿔 보고, 그래도 크면 에러
                rc_ = self._new_client_rect()
                if rc_ and (rc_[2] - rc_[0] > s["max_width"] or rc_[2] - rc_[0] < 700):    # 너무 크거나 너무 작음
                    if s.get("fix_res") and not fixed_res:
                        fixed_res = True
                        def _lg(m):
                            try:
                                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                    f.write(time.strftime("%H:%M:%S ") + m + "\n")
                            except Exception:
                                pass
                        _lg(f"게임 창이 {'큼' if rc_[2] - rc_[0] > s['max_width'] else '작음'} (가로 {rc_[2] - rc_[0]}) → 800x450으로 바꾸기")
                        self._ensure_1280(_lg)
                        self._close_res_panel()
                        self._place_new_client(_lg)
                        deadline = time.perf_counter() + s.get("timeout", 20)
                        continue
                    too_big = rc_
            oks = [] if too_big else [ok_tpl] + [templates.get(n) if templates.get(n) is not None else
                              (imread_gray(img_path(n)) if img_exists(n) else None) for n in s.get("ok_more", [])]
            for kk, base in [(kk, b) for b in oks if b is not None for kk in (s.get("ok_scales") or [1.0])]:
                ot = base if kk == 1.0 else cv2.resize(base, None, fx=kk, fy=kk)
                ox, oy, _o = fos(ot, thr)
                if ox is not None:
                    if s.get("click_ok"):
                        self._wait(0.3)
                        ox2, oy2, _o2 = fos(ot, thr)
                        if ox2 is None:
                            continue                 # 잠깐 뒤 사라짐 → 다시 확인
                        self._activate_new_client()
                        self._click(ox2, oy2, 1)      # 찾은 그 자리 클릭 (화면 터치)
                        self._wait(0.5)
                    return True
            x = ey = None
            k, best = 1.0, -1.0
            if too_big:
                x, ey, best = too_big[0], too_big[1], 1.0
            for kk in ([] if too_big else (s.get("err_scales") or [1.0])):     # 여러 크기 중 가장 잘 맞는 것
                et = err_tpl if kk == 1.0 else cv2.resize(err_tpl, None, fx=kk, fy=kk)
                xx, yy, sc = fos(et, s.get("err_threshold", thr))
                if xx is not None and sc > best:
                    x, ey, k, best = xx, yy, kk, sc
            s.pop("_err_hit", None)
            # 추가 에러 그림 (예: 창이 커서 작은 글자가 크게 보임) — [그림, 크기] 목록
            for en, kk in (s.get("err_more") or []):
                if x is not None or too_big or not img_exists(en):
                    break
                et = imread_gray(img_path(en))
                et = cv2.resize(et, None, fx=kk, fy=kk) if kk != 1.0 else et
                xx, yy, sc = fos(et, s.get("err_threshold", thr))
                if xx is not None:
                    x, ey, k = xx, yy, kk
                    s["_err_hit"] = en
            if x is not None:
                if s.get("on_error_create"):
                    # 캐릭터 없음 → 시나리오1처럼 사신 만들고 이름 정해서 진행 (Lv1 순서)
                    self._create = True
                    self._lv80 = False
                    _acc = getattr(self, "last_acc", None)
                    if _acc is not None and not _acc.get("name"):
                        _acc["name"] = gen_name(getattr(self, "_name_len_cfg", 8))
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + "캐릭터 없음 → 사신 만들기 → 출석·튜토리얼·마무리·거래\n")
                    except Exception:
                        pass
                    return True
                if s.get("on_error") == "next_account":
                    if s.get("close_client"):
                        self._close_new_client()
                    elif s.get("close_dx") is not None:
                        # 게임 창 X 누르고 '게임을 종료하시겠습니까?' → 확인
                        self._wait(0.5)
                        self._click(int(x + s["close_dx"] * k), int(ey + s["close_dy"] * k), 1)
                        q = imread_gray(img_path("마_게임종료문구.png")) if img_exists("마_게임종료문구.png") else None
                        end = time.perf_counter() + 8
                        while q is not None and time.perf_counter() < end and not self.stop_flag.is_set():
                            qx, qy, _s = find_on_screen(q, 0.85)
                            if qx is not None:
                                self._wait(0.4)
                                self._click(qx + 88, qy + 80, 1)
                                break
                            time.sleep(0.3)
                        self._wait(4.0)
                    else:
                        self._wait(1.0)      # 창은 그대로 두고 (엔터 X) 다음 계정으로
                    return "retry"
                if s.get("field_dy") is not None:
                    # 에러 문구 아래 이름 칸을 바로 눌러서 지우고 다시 입력 (창은 안 닫음)
                    self._wait(0.3)
                    self._click(int(x + s.get("field_dx", 0) * k), int(ey + s["field_dy"] * k), 1)
                    self._wait(0.3)
                    s["_clicked_field"] = True
                    return "retry"
                # 에러창 닫기: 닫기 버튼 이미지가 있으면 클릭, 없으면 엔터
                dis = templates.get(s.get("dismiss_image", ""))
                closed = False
                if dis is not None:
                    end = time.perf_counter() + 5
                    while time.perf_counter() < end and not self.stop_flag.is_set():
                        dx, dy, _ = fos(dis, thr)
                        if dx is not None:
                            self._wait(0.2)
                            self._click(dx, dy, 1)
                            closed = True
                            break
                        time.sleep(0.25)
                if not closed:
                    self.kb.press(keyboard.Key.enter)
                    self.kb.release(keyboard.Key.enter)
                self._wait(1.0)
                return "retry"
            if time.perf_counter() > deadline:
                if s.get("timeout_ok"):
                    return True
                if s.get("timeout_retry"):
                    # 성공도 아는 에러도 아님 → 뜬 창 닫고(엔터) 이름 다시 입력
                    self.kb.press(keyboard.Key.enter)
                    self.kb.release(keyboard.Key.enter)
                    self._wait(1.0)
                    return "retry"             # 결과 문구를 못 봤어도 그냥 진행 (다음 단계가 확인)
                if s.get("on_error") == "next_account":
                    s["_timeout"] = True
                    return "retry"          # 밤새 돌 때 멈추지 않고 다음 계정으로
                return f"'{s.get('memo')}': {s.get('timeout', 20)}초 동안 성공/에러 둘 다 안 보임"
            time.sleep(0.25)
        return True

    def _ensure_800_rect(self, rect_fn, log=None):
        """rect_fn()이 돌려주는 창이 크면(가로 1000 이상) ≡ → 게임 해상도 → 800x450 → 저장"""
        old = self._new_client_rect
        try:
            self._new_client_rect = rect_fn
            return self._ensure_1280(log)
        finally:
            self._new_client_rect = old

    def _win_rect(self, h):
        try:
            import ctypes
            from ctypes import wintypes
            r = wintypes.RECT()
            if ctypes.windll.user32.GetWindowRect(h, ctypes.byref(r)):
                return (r.left, r.top, r.right, r.bottom)
        except Exception:
            pass
        return None

    def _win_title(self, h):
        try:
            import ctypes
            u = ctypes.windll.user32
            n = u.GetWindowTextLengthW(h)
            b = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, b, n + 1)
            return b.value
        except Exception:
            return ""

    def _move_win(self, h, x, y):
        """창을 (x, y)로 옮김: 먼저 Windows 명령으로, 안 되면 제목줄을 끌어서"""
        try:
            import ctypes
            u = ctypes.windll.user32
            u.ShowWindow(h, 9)                                   # 최소화돼 있으면 되살림
            u.SetWindowPos(h, 0, int(x), int(y), 0, 0, 0x0001 | 0x0004)   # NOSIZE | NOZORDER
            time.sleep(0.4)
            r = self._win_rect(h)
            if r and abs(r[0] - x) <= 12 and abs(r[1] - y) <= 12:
                return True
            if r:                                                 # 끌어서 옮기기
                sx, sy = int(r[0] + (r[2] - r[0]) * 0.45), int(r[1] + 18)
                self.ms.position = (sx, sy)
                time.sleep(0.15)
                self.ms.press(mouse.Button.left)
                steps = 20
                for i in range(1, steps + 1):
                    self.ms.position = (int(sx + (x - r[0]) * i / steps), int(sy + (y - r[1]) * i / steps))
                    time.sleep(0.02)
                self.ms.release(mouse.Button.left)
                time.sleep(0.4)
                r = self._win_rect(h)
                return bool(r) and abs(r[0] - x) <= 15 and abs(r[1] - y) <= 15
        except Exception:
            pass
        return False

    def layout_setup(self):
        """[화면 세팅] 받는 캐릭터 창 → 왼쪽 위, 본캐('악몽') 창 → 오른쪽 아래, 접속기 → 오른쪽 위,
        큰 창은 800x450으로 줄임. 새 게임 창 자리는 실행할 때 매크로가 알아서 옮김."""
        if self.running:
            return
        if sys.platform != "win32":
            self.set_status("화면 세팅은 윈도우에서만 됩니다", "#ff7675")
            return
        self.running = True
        self.stop_flag.clear()
        self.set_status("🖥 화면 세팅 중… (마우스 건드리지 마세요, F8 = 멈춤)", "#ffeaa7")

        def work():
            msgs = []
            L = msgs.append
            try:
                import ctypes
                u = ctypes.windll.user32
                try:
                    dpi = u.GetDpiForSystem()
                except Exception:
                    dpi = 96
                if dpi != 96:
                    L(f"⚠ 윈도우 배율이 {round(dpi / 96 * 100)}% 예요 → 100%로 바꿔주세요 (디스플레이 설정 → 배율)")
                with mss.mss() as sc:
                    mons = sc.monitors[1:]
                prim = next((m for m in mons if m["left"] <= 0 < m["left"] + m["width"]
                             and m["top"] <= 0 < m["top"] + m["height"]), mons[0])
                ml, mt, mw, mh = prim["left"], prim["top"], prim["width"], prim["height"]
                wb = self._work_bottom(ml + mw // 2, mt + mh // 2) or (mt + mh - 48)
                def _gamelike(h):
                    r = self._win_rect(h)        # 게임 창은 가로가 더 김 (접속기는 세로로 김)
                    return bool(r) and (r[2] - r[0]) > (r[3] - r[1]) and (r[2] - r[0]) >= 600
                wins = [h for h in self._list_lineage_hwnds() if u.IsWindowVisible(h) and _gamelike(h)]
                mains = [h for h in wins if "악몽" in self._win_title(h)]
                recvs = [h for h in wins if h not in mains]
                if not recvs:
                    L("❌ 받는 캐릭터 창(리니지M)이 안 보여요 → 받는 캐릭터로 게임을 먼저 켜주세요")
                if len(recvs) > 1:
                    L(f"⚠ 리니지M 창이 {len(recvs)}개 떠 있어요 → 받는 캐릭터 창 하나만 남기고 꺼주세요 (제일 왼쪽 위 창을 받는 창으로 씀)")
                    recvs.sort(key=lambda h: (self._win_rect(h) or (9999, 9999))[0] + (self._win_rect(h) or (9999, 9999))[1])
                todo = [("받는 캐릭터", recvs[0])] if recvs else []
                todo += [("본캐", h) for h in mains[:1]]
                # 1) 해상도 800x450
                for nm, h in todo:
                    if self.stop_flag.is_set():
                        break
                    r = self._win_rect(h)
                    if r and r[2] - r[0] >= 1000:
                        L(f"{nm} 창이 큼 (가로 {r[2] - r[0]}) → 800x450으로 바꿈")
                        u.ShowWindow(h, 9)
                        try:
                            u.SetForegroundWindow(h)
                        except Exception:
                            pass
                        time.sleep(0.5)
                        ok = self._ensure_800_rect(lambda hh=h: self._win_rect(hh), log=lambda m: None)
                        L(f"  → {'완료' if ok else '실패 (손으로 ≡ → 게임 해상도 → 800x450 해주세요)'}")
                    elif r:
                        L(f"{nm} 창 크기 OK (가로 {r[2] - r[0]})")
                # 2) 자리 옮기기
                for nm, h in todo:
                    if self.stop_flag.is_set():
                        break
                    r = self._win_rect(h)
                    if not r:
                        continue
                    W, H = r[2] - r[0], r[3] - r[1]
                    if nm == "받는 캐릭터":
                        x, y = ml, mt
                        where = "왼쪽 위"
                    else:
                        x, y = ml + mw - W, max(mt, wb - H)
                        where = "오른쪽 아래"
                    ok = self._move_win(h, x, y)
                    L(f"{nm} 창 → {where} {'✔' if ok else '✖ (손으로 옮겨주세요)'}")
                # 3) 접속기 → 오른쪽 위
                lp = None
                for n, (rx, ry) in LAUNCHER_REF.items():
                    if img_exists(n):
                        x0, y0, _ = find_on_screen(imread_gray(img_path(n)), 0.85)
                        if x0 is not None:
                            lp = (x0, y0)
                            break
                if lp:
                    from ctypes import wintypes
                    hw = u.WindowFromPoint(wintypes.POINT(int(lp[0]), int(lp[1])))
                    hw = u.GetAncestor(hw, 2) if hw else 0
                    r = self._win_rect(hw) if hw else None
                    if r and r[2] - r[0] < 1200:
                        ok = self._move_win(hw, ml + mw - (r[2] - r[0]), mt)
                        L(f"접속기 → 오른쪽 위 {'✔' if ok else '✖ (손으로 옮겨주세요)'}")
                else:
                    L("⚠ 접속기를 못 찾았어요 → 접속기를 켜고 로그인 화면(ID·PW 칸)이 보이게 해주세요")
                L("새 게임 창은 실행(F10)하면 매크로가 " +
                  ("왼쪽 아래" if globals().get("SHARE") or getattr(self, "_pc_mode", "") == "노트북용" else "위쪽 가운데") +
                  "로 옮겨요")
            except Exception as e:
                L(f"❌ 화면 세팅 오류: {e}")
            finally:
                self.running = False
            try:
                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                    for m in msgs:
                        f.write(time.strftime("%H:%M:%S ") + "[화면 세팅] " + m + "\n")
            except Exception:
                pass
            bad = any(m.startswith(("❌", "⚠")) or "✖" in m for m in msgs)

            def show():
                self.set_status("🖥 화면 세팅 끝" + (" — 확인할 것 있음" if bad else " — 이제 F10으로 실행"),
                                "#ff7675" if bad else "#55efc4")
                messagebox.showinfo("화면 세팅", "\n".join(msgs) + ("\n\n이제 [▶ 실행 (F10)] 누르면 됩니다." if not bad else ""))
            self.ui(show)
        threading.Thread(target=work, daemon=True).start()

    def _ensure_1280(self, log=None):
        """새 게임 창이 1280x720보다 크면 직접 해상도를 바꿈:
        (판이 열려 있으면 바로) ≡ → 게임 해상도 → 1280x720 → 3초 → 저장 → 판 닫힐 때까지 확인"""
        def L(m):
            if log:
                log(m)
        def tpl(n):
            return imread_gray(img_path(n)) if img_exists(n) else None
        T = {k: tpl(n) for k, n in (("menu", "14a_메뉴.png"), ("res", "14b_게임해상도.png"),
                                     ("r1280", "14c_800x450.png" if img_exists("14c_800x450.png") else "14c_1280x720.png"),
                                     ("save", "14d_저장.png"),
                                     ("cancel", "s1_해상도취소.png"))}
        if any(v is None for v in T.values()):
            return False

        def wait_find(t, thr=0.85, sec=6.0, rect=None):
            end = time.perf_counter() + sec
            while time.perf_counter() < end and not self.stop_flag.is_set():
                if rect:
                    x, y, _ = find_best_for_window(t, 0.72, rect, None, strict=True)
                else:
                    x, y, _ = find_on_screen(t, thr)
                if x is not None:
                    return x, y
                time.sleep(0.3)
            return None
        def ok_size(r):
            return 700 <= r[2] - r[0] < 1000       # 800x450 창 (테두리 포함 가로 약 860~890)
        for attempt in range(2):
            rc = self._new_client_rect()
            if not rc or ok_size(rc):
                return True
            if find_on_screen(T["cancel"], 0.9)[0] is None:          # 판이 닫혀 있으면 ≡부터
                L(f"해상도 바꾸기 {attempt + 1}번째: ≡ → 게임 해상도")
                self._click(int(rc[0] + (rc[2] - rc[0]) * 0.45), int(rc[1] + 20), 1)   # 창 활성화(제목줄)
                time.sleep(0.5)
                p = wait_find(T["menu"], rect=(rc[0] - 10, rc[1] - 10, rc[2] + 10, rc[3] + 10))
                if not p:
                    continue
                self._click(*p, 1)
                p = wait_find(T["res"])
                if not p:
                    continue
                self._click(*p, 1)
            p = wait_find(T["r1280"])
            if not p:
                continue
            self._click(*p, 1)
            L("800x450 선택 → 3초 뒤 저장 (저장이 없으면 그냥 넘어감)")
            if not self._wait(3.0):
                return False
            p = wait_find(T["save"])
            if p:
                self._click(*p, 1)
            end = time.perf_counter() + 6
            while time.perf_counter() < end and find_on_screen(T["cancel"], 0.9)[0] is not None:
                time.sleep(0.3)
            time.sleep(2.0)                                           # 창 크기 바뀔 시간
        rc = self._new_client_rect()
        return bool(rc) and ok_size(rc)

    def _place_new_client(self, log=None):
        """해상도 800x450으로 줄어든 새 게임 창을 '그 모니터 위쪽 가운데'로 옮김
        (사용자가 손으로 하던 것처럼 제목줄을 잡고 끌어서 옮김)"""
        log = log or (lambda m: None)
        try:
            self._activate_new_client()
            time.sleep(0.5)
        except Exception:
            pass
        rc = self._new_client_rect()
        if not rc:
            log("창 옮기기: 새 게임 창을 못 찾음 → 그대로 진행")
            return False
        if not getattr(self, "_new_client_hwnd", None) and not getattr(self, "_place_test", False):
            # Windows 창 목록으로 '이번 새 창'을 확실히 못 잡으면 안 옮김 (ewfw·본캐 창을 끌면 안 되니까)
            log("창 옮기기: 새 창을 확실히 못 잡음 → 안 옮기고 진행")
            return False
        L, T, R, B = rc
        W = R - L
        if W >= 1000:
            log(f"창 옮기기: 창이 아직 큼 (가로 {W}) → 안 옮김")
            return False
        try:
            with mss.mss() as sc:
                mons = sc.monitors[1:]
        except Exception:
            return False
        cx, cy = (L + R) / 2, (T + B) / 2
        mon = next((m for m in mons if m["left"] <= cx < m["left"] + m["width"]
                    and m["top"] <= cy < m["top"] + m["height"]), None)
        if mon is None:
            mon = min(mons, key=lambda m: (m["left"] + m["width"] / 2 - cx) ** 2 + (m["top"] + m["height"] / 2 - cy) ** 2)
        H = B - T
        # 창 테두리 그림자·살짝 걸치는 정도(30칸)는 겹친 걸로 안 봄 → 지금 집(큰 모니터) 배치는 그대로
        if getattr(self, "_pc_mode", "데스크탑용") == "노트북용":
            _obs = self._other_lineage_rects()
            _lr = self._launcher_rect()
            if _lr:
                _obs.append(_lr)          # 접속기도 피함 (접속기가 항상 맨 위라 게임 창을 가림)
            others = [(o[0] + 30, o[1] + 30, o[2] - 30, o[3] - 30) for o in _obs]
        else:
            others = []          # 데스크탑용: 예전처럼 항상 위쪽 가운데

        def ov(x, y):
            return sum(max(0, min(x + W, o[2]) - max(x, o[0])) * max(0, min(y + H, o[3]) - max(y, o[1]))
                       for o in others)
        ml, mt, mw, mh = mon["left"], mon["top"], mon["width"], mon["height"]
        # 아래쪽은 '작업표시줄 위'까지만 (작업표시줄에 가리면 아래 버튼을 못 누름)
        wb = self._work_bottom(ml + mw // 2, mt + mh // 2) or (mt + mh - 48)
        Hs = max(H, 510)                       # 창 테두리·제목줄까지 넉넉히
        by = max(mt, wb - Hs - 6)
        cands = [("위쪽 가운데", ml + (mw - W) // 2, mt), ("위쪽 오른쪽", ml + mw - W, mt),
                 ("위쪽 왼쪽", ml, mt), ("아래쪽 가운데", ml + (mw - W) // 2, by),
                 ("아래쪽 오른쪽", ml + mw - W, by), ("아래쪽 왼쪽", ml, by)]
        if getattr(self, "_pc_mode", "데스크탑용") == "노트북용":
            # 노트북: 왼쪽 아래가 1순위 (겹치면 그때만 다른 자리)
            cands.sort(key=lambda c: c[0] != "아래쪽 왼쪽")
        else:
            # 데스크탑: 위쪽 가운데 — 단, ewfw(통장) 창과 겹치면 그 창 오른쪽 끝 바로 옆으로 살짝 밀기
            try:
                pos = tuple(int(v) for v in open(os.path.join(BASE_DIR, "받는창위치.txt"),
                                                 encoding="utf-8").read().strip().split(","))[:2]
                rr = next((o for o in self._other_lineage_rects()
                           if abs(o[0] - pos[0]) <= 25 and abs(o[1] - pos[1]) <= 25), None)
            except Exception:
                rr = None
            if rr:
                nm, nx, ny = cands[0]
                if nx < rr[2] - 10 and nx + W > rr[0] + 10 and ny < rr[3] - 10 and ny + H > rr[1] + 10:
                    nx2 = min(int(rr[2]) + 8, ml + mw - W)
                    cands[0] = ("위쪽 (ewfw 창 오른쪽 옆)", nx2, ny)
        # 다른 리니지M 창(ewfw·본캐)과 안 겹치는 자리 중 첫 번째 (화면이 작은 노트북용) / 다 겹치면 제일 덜 겹치는 곳
        free = [c for c in cands if ov(c[1], c[2]) == 0]
        where, tx, ty = free[0] if free else min(cands, key=lambda c: ov(c[1], c[2]))
        if others and not free:
            log("창 옮기기: 화면이 작아서 어디로 가도 다른 리니지M 창과 겹침 → 제일 덜 겹치는 곳으로")
        if abs(L - tx) <= 15 and abs(T - ty) <= 15:
            log(f"창 옮기기: 이미 {where}에 있음")
            return True
        # 1) Windows 명령으로 바로 옮기기 (끌기보다 확실함)
        _h = getattr(self, "_new_client_hwnd", None)
        if _h and sys.platform == "win32":
            try:
                import ctypes
                _wr = self._win_rect(_h)
                if _wr:
                    ctypes.windll.user32.SetWindowPos(_h, 0, int(_wr[0] + tx - L), int(_wr[1] + ty - T), 0, 0,
                                                      0x0001 | 0x0004)      # NOSIZE | NOZORDER
                    time.sleep(0.6)
                    rc2 = self._new_client_rect()
                    if rc2 and abs(rc2[0] - tx) <= 20 and abs(rc2[1] - ty) <= 20:
                        log(f"창 옮기기: {where}로 옮김 ({rc2[0]},{rc2[1]})")
                        return True
                    if rc2:
                        L, T, R, B = rc2
            except Exception:
                pass
        # 2) 안 되면 제목줄을 잡고 끌기
        for _try in range(2):
            gx, gy = L + int(W * 0.4), T + 18          # 제목줄 빈 곳 (리니지M 글자와 ≡ 사이)
            self.ms.position = (gx, gy)
            time.sleep(0.2)
            self.ms.press(mouse.Button.left)
            time.sleep(0.3)
            dx, dy = tx - L, ty - T
            for k in range(1, 21):
                self.ms.position = (gx + dx * k // 20, gy + dy * k // 20)
                time.sleep(0.02)
            time.sleep(0.3)
            self.ms.release(mouse.Button.left)
            time.sleep(1.0)
            rc2 = self._new_client_rect()
            if not rc2:
                break
            L, T, R, B = rc2
            if abs(L - tx) <= 20 and abs(T - ty) <= 20:
                log(f"창 옮기기: {where}로 옮김 ({L},{T})")
                return True
        log("창 옮기기: 다 못 옮김 → 그대로 진행")
        return False

    def _close_res_panel(self):
        """에뮬레이터 '게임 해상도' 설정판이 열려 있으면 [취소]로 닫기
        (이미 1280x720이면 [저장]이 비활성이라 판이 안 닫히고 오른쪽 ewfw 창을 가림)"""
        if not img_exists("s1_해상도취소.png"):
            return False
        t = imread_gray(img_path("s1_해상도취소.png"))
        x, y, _s = find_on_screen(t, 0.9)
        if x is None:
            return False
        # 먼저 [저장]을 눌러봄 (1280x720을 골라 놓고 저장만 안 된 경우 → 취소하면 해상도가 원래대로 돌아감)
        if img_exists("14d_저장.png"):
            sx, sy, _ = find_on_screen(imread_gray(img_path("14d_저장.png")), 0.85)
            if sx is not None:
                self._click(sx, sy, 1)
                end = time.perf_counter() + 4
                while time.perf_counter() < end:
                    time.sleep(0.3)
                    if find_on_screen(t, 0.9)[0] is None:
                        time.sleep(1.5)
                        return True
        x, y, _s = find_on_screen(t, 0.9)
        if x is not None:
            self._click(x, y, 1)               # 저장이 안 되면(이미 같은 해상도) 취소로 닫기
            time.sleep(0.8)
        return True

    def _auto_shot(self, raw, memo, full=False):
        """자동 장면 저장: 매크로가 뭔가 누를 때마다 그 순간 화면을 '장면캡처_자동' 폴더에 저장 (최근 3000장만 보관)"""
        if raw is None or not getattr(self, "_auto_cap", False):
            return
        try:
            d = os.path.join(BASE_DIR, "장면캡처_자동")
            os.makedirs(d, exist_ok=True)
            self._shot_n = getattr(self, "_shot_n", 0) + 1
            if self._shot_n % 200 == 1:
                fs = sorted(os.listdir(d))
                for f in fs[:max(0, len(fs) - 3000)]:
                    try:
                        os.remove(os.path.join(d, f))
                    except Exception:
                        pass
            img = cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR) if raw.ndim == 3 and raw.shape[2] == 4 else raw
            if full:
                rc = self._new_client_rect()
                if rc:
                    with mss.mss() as sc:
                        m0 = sc.monitors[0]
                    l, t = max(0, rc[0] - m0["left"]), max(0, rc[1] - m0["top"])
                    img = img[t:rc[3] - m0["top"], l:rc[2] - m0["left"]]
            acc = getattr(self, "last_acc", None) or {}
            name = re.sub(r'[\\/:*?"<>|\s]+', "_", f"{time.strftime('%m%d_%H%M%S')}_{self._shot_n:05d}_{acc.get('id', '')}_{memo}")[:90]
            ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])
            if ok:
                buf.tofile(os.path.join(d, name + ".jpg"))
        except Exception:
            pass

    def _save_stuck(self, frame, memo, log_path):
        """막힌 순간 화면 + 실행기록 마지막 부분을 '막힘기록' 폴더에 저장"""
        try:
            d = os.path.join(BASE_DIR, "막힘기록")
            os.makedirs(d, exist_ok=True)
            stamp = time.strftime("%m%d_%H%M%S")
            acc = getattr(self, "last_acc", None) or {}
            name = re.sub(r'[\\/:*?"<>|]', "_", f"{stamp}_{acc.get('id', '')}_{memo}")[:80]
            raw = frame[3].get("raw")
            if raw is not None:
                ok, buf = cv2.imencode(".png", cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR))
                if ok:
                    buf.tofile(os.path.join(d, name + ".png"))
            if os.path.exists(log_path):
                with open(log_path, encoding="utf-8", errors="ignore") as f:
                    tail = f.readlines()[-60:]
                with open(os.path.join(d, name + ".txt"), "w", encoding="utf-8") as f:
                    f.writelines(tail)
        except Exception:
            pass

    def _close_new_client(self):
        """모니터 가운데에 뜬 새 게임 창 하나만 닫기 (구석에 줄여둔 본캐·ewfw 창은 안 건드림)"""
        closed = False
        self._new_client_hwnd = None
        rect = self._new_client_rect()
        h = getattr(self, "_new_client_hwnd", None)
        if h and self._is_receiver_hwnd(h):
            self._srv_log("🛡 끄려던 창이 통장 창 자리 → 안 끔")
            self._new_client_hwnd = None
            return False
        if rect and h and sys.platform == "win32" and self._is_hung(h):
            self._srv_log("🧹 이번 계정 창이 '응답 없음' → 강제 종료")
            self._kill_hwnd(h)
            self._wait(3.0)
            return True
        if rect and h and sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.PostMessageW(h, 0x0010, 0, 0)     # WM_CLOSE
            closed = True
        elif rect and sys.platform != "win32":
            self._click(int(rect[2] - 75), int(rect[1] + 21), 1)   # 그 창 제목줄의 X
            closed = True
        if not closed:
            return False        # 이번 계정 창을 확실히 못 잡음 → 아무 창도 안 끔 (ewfw·본캐 보호)
        q = imread_gray(img_path("마_게임종료문구.png")) if img_exists("마_게임종료문구.png") else None
        end = time.perf_counter() + 8
        while q is not None and time.perf_counter() < end and not self.stop_flag.is_set():
            qx, qy, _s = find_on_screen(q, 0.85)
            if qx is not None:
                self._wait(0.4)
                self._click(qx + 88, qy + 80, 1)
                break
            time.sleep(0.3)
        self._wait(4.0)
        try:
            if h and sys.platform == "win32" and __import__("ctypes").windll.user32.IsWindow(h):
                self._srv_log("🧹 이번 계정 창이 안 꺼짐 → 강제 종료")
                self._kill_hwnd(h)
                self._wait(2.0)
        except Exception:
            pass
        return closed

    def _is_hung(self, h):
        """창이 '응답 없음' 상태인지 (서버 강제 종료 뒤 게임이 멈춘 경우)"""
        try:
            return bool(h) and sys.platform == "win32" and bool(__import__("ctypes").windll.user32.IsHungAppWindow(h))
        except Exception:
            return False

    def _kill_hwnd(self, h):
        """그 창의 프로그램을 바로 강제 종료 (응답 없는 창은 눌러도 하얘지고 '프로그램 닫기' 창만 뜸)"""
        try:
            import ctypes
            import ctypes.wintypes as wt
            pid = wt.DWORD()
            ctypes.windll.user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            hp = ctypes.windll.kernel32.OpenProcess(0x0001, False, pid.value)
            if hp:
                ctypes.windll.kernel32.TerminateProcess(hp, 0)
                ctypes.windll.kernel32.CloseHandle(hp)
                return True
        except Exception:
            pass
        return False

    def _kill_hung(self):
        """응답 없는 리니지M 창 전부 강제 종료 → 몇 개 껐는지"""
        n = 0
        for h in list(self._list_lineage_hwnds()):
            if self._is_hung(h) and self._kill_hwnd(h):
                n += 1
        if n:
            self._srv_log(f"🧹 '응답 없음' 리니지M 창 {n}개 → 강제 종료 ('프로그램 닫기'와 같음)")
            time.sleep(2)
        return n

    def _recover_test(self):
        """[복구 시험] — 서버가 끊긴 것처럼 복구 순서를 그대로 해 봄"""
        if not messagebox.askyesno("복구 시험", "서버가 끊긴 것처럼 복구를 시험합니다.\n\n"
                                   "· 리니지M 창을 전부 끄고\n· 접속기 '서버 온라인' 확인\n· 3분 기다린 뒤 통장 로그인\n"
                                   "· 시나리오2 다시 시작\n\n지금 할까요?", parent=self.root):
            return
        self._srv_log("🧪 [복구 시험] 버튼 → 서버 끊김처럼 복구 시작")
        if self.running:
            self._srv_flag = True                  # 하던 계정 멈추고 복구로
        else:
            threading.Thread(target=self._recover_server, daemon=True).start()

    # ================= 서버 리부트(접속 끊김) 자동 복구 =================
    def _srv_log(self, m):
        try:
            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + m + "\n")
        except Exception:
            pass

    def _launcher_off_now(self):
        """접속기 위치 (기준 위치에서 옮겨진 만큼) — 접속기 'ID' 글자로 찾음"""
        try:
            t = imread_gray(img_path("s2_idlabel.png")) if img_exists("s2_idlabel.png") else None
            if t is not None:
                x, y, _sc = find_on_screen(t, 0.8)
                if x is not None:
                    rx, ry = LAUNCHER_REF["s2_idlabel.png"]
                    self._launch_off = (int(x - rx), int(y - ry))
                    return self._launch_off
        except Exception:
            pass
        return getattr(self, "_launch_off", None)

    def _online_now(self):
        """지금 화면의 접속기에 '● 서버 온라인'이 보이는지 (누르지 않고 보기만)"""
        t = imread_gray(img_path("접속기_서버온라인.png")) if img_exists("접속기_서버온라인.png") else None
        if t is None:
            return None
        try:
            with mss.mss() as sc:
                shot = np.array(sc.grab(sc.monitors[0]))
            g = cv2.cvtColor(shot, cv2.COLOR_BGRA2GRAY)
            r = cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)
            _, v, _, l = cv2.minMaxLoc(r)
            if v < 0.8:
                return False
            cx, cy = l[0] + t.shape[1] // 2, l[1] + t.shape[0] // 2
            dot = shot[max(0, cy - 3):cy + 4, max(0, cx - 51):cx - 43, :3].reshape(-1, 3).mean(0)   # BGR
            return bool(dot[1] - dot[2] > 50 or v >= 0.92)
        except Exception:
            return None

    def _server_online(self, refresh=True):
        """접속기 '● 서버 온라인' 확인 → True 온라인 / False 아님 / None 모름(접속기 못 찾음)
        ① 누르지 않고 먼저 봄 → ② ↻ 누르고 마우스를 비킨 뒤 15초 동안 1초마다 다시 봄"""
        if self._online_now():
            return True
        off = self._launcher_off_now()
        if not off:
            return None
        if refresh:
            self._click(SRV_REF_RELOAD[0] + off[0], SRV_REF_RELOAD[1] + off[1], 1)
            try:
                self.ms.position = (off[0] + 280, off[1] + 90)      # 접속기 로고 쪽으로 마우스 비키기
            except Exception:
                pass
            for _ in range(15):
                time.sleep(1.0)
                if self._online_now():
                    return True
        # 진단용: 접속기 화면 저장
        try:
            with mss.mss() as sc:
                shot = np.array(sc.grab(sc.monitors[0]))
            x0, y0 = max(0, off[0] + 300 - sc.monitors[0]["left"]), max(0, off[1] + 240 - sc.monitors[0]["top"])
            d = os.path.join(BASE_DIR, "막힘기록")
            os.makedirs(d, exist_ok=True)
            cv2.imencode(".png", shot[y0:y0 + 110, x0:x0 + 220])[1].tofile(
                os.path.join(d, time.strftime("%m%d_%H%M%S") + "_서버확인.png"))
        except Exception:
            pass
        return False

    def _disconnect_seen(self):
        """'서버와 접속이 끊어졌습니다' 문구 (images 폴더의 서버끊김*.png) 가 리니지M 창에 보이는지.
        창 크기마다 글자 크기가 달라서 0.6~1.5배로 바꿔 가며 찾음"""
        tpls = getattr(self, "_dc_tpls", None)
        if tpls is None:
            tpls = []
            for d in (IMG_DIR, IMG_DIR_LAP):
                try:
                    for f in sorted(os.listdir(d)):
                        if f.startswith("서버끊김") and f.endswith(".png"):
                            t = imread_gray(os.path.join(d, f))
                            if t is not None:
                                tpls += [cv2.resize(t, None, fx=k, fy=k) for k in np.arange(0.6, 1.51, 0.05)]
                except Exception:
                    pass
            self._dc_tpls = tpls
        if not tpls:
            return False
        try:
            with mss.mss() as sc:
                mon = sc.monitors[0]
                shot = cv2.cvtColor(np.array(sc.grab(mon)), cv2.COLOR_BGRA2GRAY)
            areas = []
            if sys.platform == "win32":
                import ctypes
                from ctypes import wintypes
                for h in self._list_lineage_hwnds():
                    rc = wintypes.RECT()
                    if ctypes.windll.user32.GetWindowRect(h, ctypes.byref(rc)) and rc.right - rc.left > 200:
                        areas.append((max(0, rc.left - mon["left"]), max(0, rc.top - mon["top"]),
                                      rc.right - mon["left"], rc.bottom - mon["top"]))
            if not areas:
                areas = [(0, 0, shot.shape[1], shot.shape[0])]
            for x0, y0, x1, y1 in areas:
                g = shot[y0:y1, x0:x1]
                for t in tpls:
                    if t.shape[0] >= g.shape[0] or t.shape[1] >= g.shape[1]:
                        continue
                    if cv2.minMaxLoc(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED))[1] >= 0.72:
                        return True
        except Exception:
            return False
        return False

    def _server_lost_check(self, why=""):
        """막혔을 때·로그인 실패 때: 접속 끊김 문구가 보이거나 접속기에서 서버가 온라인이 아니면 True"""
        if self._disconnect_seen():
            self._srv_log(f"🔌 '서버와 접속이 끊겼습니다' 문구 보임 {why}")
            return True
        # 잘못 판단하면 받는 캐릭터까지 꺼 버리니까: 20초 간격으로 3번 다 '온라인 아님'일 때만
        for k in range(3):
            st = self._server_online(True)
            if st is not False:
                return False
            if k < 2:
                self._srv_log(f"🔍 접속기 서버 온라인이 안 보임 {why} → 20초 뒤 다시 확인 ({k + 1}/3)")
                if not self._wait(20):
                    return False
        self._srv_log(f"🔌 접속기에서 서버가 온라인이 아님 (3번 확인) {why}")
        return True

    def _dismiss_error_popups(self):
        """게임이 비정상 종료될 때 뜨는 창 자동으로 닫기:
        'LineageM.exe - 0xE0000014' (ncguard 기록 창), 접속기 'OwnedGameExited' 같은 알림창"""
        if sys.platform != "win32":
            return 0
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        found = []
        hung_dlg = []

        def _txt(h):
            n = u.GetWindowTextLengthW(h)
            b = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, b, n + 1)
            return b.value.strip()

        def _cls(h):
            b = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(h, b, 64)
            return b.value

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(h, _l):
            try:
                if not u.IsWindowVisible(h):
                    return True
                t = _txt(h)
                if t.startswith("LineageM.exe") or (t == "리니지M 접속기" and _cls(h) == "#32770"):
                    found.append((h, t))
                elif t.startswith("리니지M") and "접속기" not in t and _cls(h) == "#32770":
                    hung_dlg.append(h)         # '프로그램이 응답하지 않습니다' 창
            except Exception:
                pass
            return True
        try:
            u.EnumWindows(cb, 0)
        except Exception:
            return 0
        if hung_dlg:
            # 응답 없는 게임 창 → 프로그램 닫기 (강제 종료하면 이 창도 같이 사라짐)
            if not self._kill_hung():
                for h in hung_dlg:
                    try:
                        u.PostMessageW(h, 0x0010, 0, 0)
                    except Exception:
                        pass
        for h, t in found:
            msg = ""
            try:
                parts = []

                @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
                def ccb(c, _l):
                    if _cls(c) == "Static":
                        x = _txt(c)
                        if x:
                            parts.append(x)
                    return True
                u.EnumChildWindows(h, ccb, 0)
                msg = " ".join(parts)[:80]
            except Exception:
                pass
            try:
                u.PostMessageW(h, 0x0010, 0, 0)          # WM_CLOSE (= 확인/닫기)
            except Exception:
                pass
            seen = self.__dict__.setdefault("_popup_seen", set())
            if h in seen:
                continue
            seen.add(h)
            self._srv_log(f"🧯 오류 알림창 닫음: {t}" + (f" ({msg})" if msg else "")
                          + " — 게임이 비정상으로 꺼질 때 뜨는 창")
        return len(found)

    def _srv_watch(self):
        """돌리는 중 20초마다 '접속 끊김' 문구 확인 (문구 그림이 있을 때만)"""
        try:
            if self.running or getattr(self, "_recovering", False):
                self._dismiss_error_popups()
        except Exception:
            pass
        try:
            if self.running and not getattr(self, "_srv_flag", False) and not getattr(self, "_recovering", False) \
                    and not getattr(self, "_hunting", False):
                hung = [h for h in self._list_lineage_hwnds() if self._is_hung(h)]
                self._hung_n = (getattr(self, "_hung_n", 0) + 1) if hung else 0
                if self._hung_n >= 3:
                    self._hung_n = 0
                    self._srv_flag = True
                    self._srv_log(f"🔌 리니지M 창 {len(hung)}개가 1분 가까이 '응답 없음' (서버 강제 종료로 보임) → 복구 시작")
                elif self._disconnect_seen():
                    self._srv_flag = True
                    self._srv_log("🔌 '서버와 접속이 끊겼습니다' 문구 보임 → 하던 것 멈추고 복구 시작")
        except Exception:
            pass
        _t = threading.Timer(20, self._srv_watch)
        _t.daemon = True
        _t.start()

    def _close_all_lineage(self):
        """리니지M 창 전부 끄기 (서버 끊김 뒤)"""
        if sys.platform != "win32":
            return
        import ctypes
        import ctypes.wintypes as wt
        u = ctypes.windll.user32
        q = imread_gray(img_path("마_게임종료문구.png")) if img_exists("마_게임종료문구.png") else None
        self._kill_hung()
        hs = list(self._list_lineage_hwnds())
        for h in hs:
            try:
                if not u.IsWindow(h):
                    continue
                u.ShowWindow(h, 9)
                u.SetForegroundWindow(h)
                time.sleep(0.4)
                self._tap(keyboard.Key.esc)
                time.sleep(0.4)
                u.PostMessageW(h, 0x0010, 0, 0)          # WM_CLOSE
                end = time.perf_counter() + 8
                while time.perf_counter() < end and u.IsWindow(h):
                    if q is not None:
                        qx, qy, _q = find_on_screen(q, 0.85)
                        if qx is not None:
                            self._click(qx + 88, qy + 80, 1)
                            time.sleep(1.0)
                    time.sleep(0.4)
            except Exception:
                pass
        time.sleep(2)
        for h in self._list_lineage_hwnds():          # 그래도 남은 창 → 프로그램 강제 종료
            try:
                pid = wt.DWORD()
                u.GetWindowThreadProcessId(h, ctypes.byref(pid))
                hp = ctypes.windll.kernel32.OpenProcess(0x0001, False, pid.value)
                if hp:
                    ctypes.windll.kernel32.TerminateProcess(hp, 0)
                    ctypes.windll.kernel32.CloseHandle(hp)
            except Exception:
                pass
        time.sleep(3)
        self._srv_log(f"🧹 리니지M 창 {len(hs)}개 끔 (남은 창 {len(self._list_lineage_hwnds())}개)")

    def _recv_account(self):
        """받는계정.txt (이 PC의 거래 받는 캐릭터 계정: '아이디 비번' 한 줄) — 깃에 안 올라가는 이 PC만의 파일"""
        try:
            with open(os.path.join(BASE_DIR, "받는계정.txt"), encoding="utf-8-sig") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    parts = [x for x in re.split(r"[\s,/]+", line) if x]
                    if len(parts) >= 2:
                        return {"id": parts[0], "pw": parts[1], "name": ""}
        except Exception:
            pass
        return None

    def _recv_login(self, acc, cfg, pos):
        """받는 캐릭터 접속: 접속기 로그인 → 화면 터치(800x450) → 입장 → 애니메이션 넘기기 → 원래 자리로 창 옮기기"""
        with open(os.path.join(BASE_DIR, "시나리오2.json"), encoding="utf-8") as f:
            raw = json.load(f)["steps"]
        steps = []
        for st in raw:
            t = st.get("type")
            if t in ("smart", "hud_lv_check", "place_client") or st.get("image") == "s2_noclass.png":
                continue
            st = dict(st)
            st.pop("only_if", None)
            if t == "click_pos" and "애니메이션" not in st.get("memo", ""):
                st["launcher_rel"] = True
            if t == "click_pos" and "애니메이션" in st.get("memo", ""):
                st.update(until_hud=True, timeout=35, rel=st.get("rel") or [0.44, 0.6])
            steps.append(st)
        last = [x for x in steps if x.get("launcher_rel")]
        if last:
            last[-1]["snap_before"] = True
        steps = [x for x in steps if not (x.get("type") == "sleep" and "애니메이션" in x.get("memo", ""))]
        run = lap_transform_steps(steps) if LAPTOP and lap_info() else steps
        templates = {}
        for st in run:
            for _, fn, _ in step_images(st):
                if fn and fn not in templates and img_exists(fn):
                    templates[fn] = imread_gray(img_path(fn))
        self._client_hwnd = None
        self._new_client_hwnd = None
        self._pre_hwnds = None
        self._launcher_off_now()
        for st in run:
            if self.stop_flag.is_set():
                return False
            sd = dict(st)
            r = self._run_step(sd, templates, cfg, acc)
            if r == "retry" and sd.get("_err_hit") == "s2_이미실행.png":
                self._srv_log("받는 캐릭터 계정이 이미 실행 중 → 접속은 건너뜀")
                return True
            if r is not True:
                self._srv_log(f"받는 캐릭터 접속 실패 ({st.get('memo') or st.get('image')}): {r}"[:200])
                return False
            time.sleep(cfg.get("step_gap", 0.5))
        h = getattr(self, "_client_hwnd", None) or getattr(self, "_new_client_hwnd", None)
        self._last_login_hwnd = h          # 본케 사냥: 방금 켠 창
        if pos and h and sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.user32.SetWindowPos(h, 0, int(pos[0]), int(pos[1]), 0, 0, 0x0001 | 0x0004)
                self._srv_log(f"받는 캐릭터 창 → 원래 자리 ({pos[0]},{pos[1]})")
            except Exception:
                pass
        # 이 창은 '이번 계정 창'이 아님 → 다음 계정이 끌 수 없게 기억 지움
        self._client_hwnd = None
        self._new_client_hwnd = None
        self._pre_hwnds = None
        try:
            os.remove(os.path.join(BASE_DIR, "새창.txt"))
        except Exception:
            pass
        return True

    def _ensure_receiver(self, cfg):
        """받는 캐릭터(통장) 창이 떠 있는지 확인 → 없으면 받는계정.txt 로 켜기 (서버 리부트 뒤 등)"""
        if sys.platform != "win32":
            return True
        rects = self._b_window_rects()
        if rects:
            rr = max(rects, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
            try:
                with open(os.path.join(BASE_DIR, "받는창위치.txt"), "w", encoding="utf-8") as f:
                    f.write(f"{rr[0]},{rr[1]}")
            except Exception:
                pass
            return True
        acc = self._recv_account()
        if not acc:
            if time.time() - getattr(self, "_recv_warn_t", 0) > 600:
                self._recv_warn_t = time.time()
                self._srv_log("⚠ 받는 캐릭터(통장) 창이 없는데 받는계정.txt 가 없어서 못 켬 → 매크로 창 [통장 계정] 버튼으로 적어 주세요")
            return False
        try:
            pos = tuple(int(v) for v in open(os.path.join(BASE_DIR, "받는창위치.txt"),
                                             encoding="utf-8").read().strip().split(","))[:2]
        except Exception:
            pos = None
        self._srv_log(f"🏦 받는 캐릭터(통장) 창이 없음 → {acc['id']} 로그인")
        for k in range(8):
            if self.stop_flag.is_set():
                return False
            if self._recv_login(acc, cfg, pos):
                self._srv_log("✅ 받는 캐릭터(통장) 켬 → 시나리오 계속")
                return True
            self._close_new_client()
            self._dismiss_error_popups()
            self._srv_log(f"받는 캐릭터 켜기 {k + 1}번째 실패 → 1분 뒤 다시 (서버가 아직 안 켜졌을 수 있음)")
            if not self._wait(60):
                return False
        self._srv_log("⚠ 받는 캐릭터를 8번 켜 봤지만 실패 → 그래도 계속")
        return False

    # ===================== 본케 사냥: 서버 온라인 → 본케 접속 → 하딘의 텔레포트 → 알비노 분지(포자림) → AUTO =====================
    HUNT_REF_W = 1461          # 본_*.png 그림을 딴 게임 화면 가로 (창 크기가 달라도 이 비율로 맞춰 찾음)

    def _hunt_account(self):
        try:
            for ln in open(os.path.join(BASE_DIR, "본케계정.txt"), encoding="utf-8"):
                ln = ln.strip()
                if ln and not ln.startswith("#"):
                    a = ln.split()
                    if len(a) >= 2:
                        return {"id": a[0], "pw": a[1], "name": "", "no": 0}
        except Exception:
            pass
        return None

    def _ask_hunt_account(self):
        """본케계정.txt 적기 (본케 아이디·비번 — 이 PC에만 저장)"""
        from tkinter import simpledialog
        cur = self._hunt_account() or {}
        i = simpledialog.askstring("본케 계정", "본케 계정 아이디:", initialvalue=cur.get("id", ""), parent=self.root)
        if not i:
            return
        pw = simpledialog.askstring("본케 계정", f"{i.strip()} 비밀번호:", show="*", parent=self.root)
        if not pw:
            return
        with open(os.path.join(BASE_DIR, "본케계정.txt"), "w", encoding="utf-8") as f:
            f.write("# 본케 계정 — 이 PC에만 있음\n" + f"{i.strip()} {pw.strip()}\n")
        messagebox.showinfo("본케 계정", f"저장했습니다: {i.strip()}\n[🗡 본케 사냥]을 누르면 서버 온라인 확인 → 접속 → 알비노 분지(포자림) → AUTO",
                            parent=self.root)

    def start_hunt(self):
        if self.running:
            self.set_status("다른 작업이 돌고 있어요 → 정지(F8) 후 다시", "#ff7675")
            return
        if not self._hunt_account():
            self._ask_hunt_account()
            if not self._hunt_account():
                return
        self.stop_flag.clear()
        self.running = True
        self._hunting = True
        self.set_status("🗡 본케 사냥 시작 (F8 정지)", "#55efc4")
        threading.Thread(target=self._hunt_run, daemon=True).start()

    def _hunt_run(self):
        """F8 누를 때까지 계속: 서버 기다림 → 본케(악몽) 접속 → 포자림 이동 → AUTO → 1분마다 지켜봄
        · 게임 창이 꺼지면(점검·튕김) → 처음부터 다시
        · 포자림이 아니게 되면(죽어서 마을 등) → 다시 이동 + AUTO"""
        log = self._srv_log
        try:
            acc = self._hunt_account()
            self._hunt_q_t = -1e9                 # 시간 충전석(Q): 알비노 AUTO 확인되면 바로 한 번
            self._hunt_keep_front = True          # 화면 읽기 전마다 본케 창 맨 앞으로 (모니터 꺼서 창이 겹쳐도 읽게)
            log(f"🗡 본케 사냥 시작: {acc['id']} (F8 누를 때까지 계속 지켜봄 · 본케 창을 계속 맨 앞으로)")
            while not self.stop_flag.is_set():
                if not self._hunt_once(acc, log):
                    if not self._wait(60):
                        return
                    continue
                self.ui(lambda: self.set_status("🗡 본케: 알비노 분지(포자림) AUTO 중 · 지켜보는 중 (F8 정지)", "#55efc4"))
                miss = 0
                while not self.stop_flag.is_set():
                    if not self._wait(60):
                        return
                    if not self._hunt_alive():
                        log("🔌 본케 게임 창이 꺼짐 (점검·튕김) → 서버 확인부터 다시")
                        self._last_login_hwnd = None
                        break
                    try:
                        _dc = self._disconnect_seen()
                    except Exception:
                        _dc = False
                    if _dc:
                        log("🔌 '접속이 끊겼습니다' 보임 → 본케 창 끄고 서버 확인부터 다시")
                        self._hunt_close()
                        self._dismiss_error_popups()
                        break
                    if self._hunt_find("본_알비노분지.png", 0.74, (1250, 240, 1461, 300)):
                        miss = 0
                        self._hunt_auto(log, quiet=True)        # 1분마다: AUTO 꺼져 있으면 다시 켬
                        # 시간 충전석: 알비노에서 AUTO 중이면 30분마다 Q (처음 도착했을 때 한 번 + 30분마다)
                        if time.perf_counter() - getattr(self, "_hunt_q_t", -1e9) >= 1800:
                            self._hunt_q_t = time.perf_counter()
                            self._hunt_front()
                            time.sleep(0.3)
                            self._tap(keyboard.KeyCode.from_vk(0x51) if sys.platform == "win32"
                                      else keyboard.KeyCode.from_char("q"))   # 한글 입력 상태여도 Q 키 자체로
                            log("⏳ 시간 충전석: Q 누름 (30분마다)")
                        continue
                    miss += 1
                    if miss >= 3:
                        log("⚠ 3분째 알비노 분지가 아님 (죽었거나 다른 곳) → 다시 이동")
                        miss = 0
                        if self._hunt_move(log):
                            log("✅ 다시 알비노 분지(포자림) · AUTO 켬")
        except Exception as e:
            log(f"⚠ 본케 사냥 오류: {e}"[:200])
        finally:
            self._hunt_keep_front = False
            self._hunt_untop()
            self.running = False
            self._hunting = False
            self.ui(lambda: self.set_status("정지됨", "#dfe6e9"))

    def _hunt_alive(self):
        h = getattr(self, "_last_login_hwnd", None)
        if not h or sys.platform != "win32":
            return False
        try:
            import ctypes
            return bool(ctypes.windll.user32.IsWindow(h))
        except Exception:
            return False

    def _hunt_once(self, acc, log):
        """서버 온라인 기다리기 → 본케 접속(이미 켜져 있으면 건너뜀) → 포자림 이동 + AUTO"""
        if not self._hunt_alive():
            h0 = self._hunt_title_hwnd()
            if h0:
                self._last_login_hwnd = h0
                log("본케(악몽) 창이 이미 켜져 있음 → 접속은 건너뛰고 그 창으로 진행")
        if not self._hunt_alive():
            t0 = time.time()
            waited = False
            last_note = 0
            while not self.stop_flag.is_set():
                st = self._server_online(True)
                if st:
                    break
                waited = True
                left = int(time.time() - t0)
                self.ui(lambda l=left: self.set_status(f"🗡 서버 기다리는 중 ({l // 60}분 {l % 60}초, F8 정지)", "#ffeaa7"))
                if time.time() - last_note >= 300:
                    last_note = time.time()
                    log(f"⏳ 서버 온라인 아님 ({left // 60}분째)" + (" · 접속기를 못 찾음" if st is None else ""))
                if not self._wait(30):
                    return False
            if self.stop_flag.is_set():
                return False
            if waited:
                log("✅ 서버 온라인 → 3분 뒤 본케 접속 (막 켜진 직후 로그인 실패 방지)")
                if not self._wait(180):
                    return False
            cfg = getattr(self, "_last_cfg", None) or {"game_keys": False, "step_gap": 0.5, "name_len": 8}
            ok = False
            for k in range(6):
                if self.stop_flag.is_set():
                    return False
                self._last_login_hwnd = None
                r = self._hunt_login(acc, cfg, log)
                if r and self._hunt_alive():
                    ok = True
                    break
                if r == "close":
                    self._hunt_close()
                self._close_new_client()
                self._dismiss_error_popups()
                log(f"본케 접속 {k + 1}번째 실패 → 1분 뒤 다시")
                if not self._wait(60):
                    return False
            if not ok:
                log("⚠ 본케 접속 6번 실패 → 1분 뒤 서버 확인부터 다시")
                return False
            log("✅ 본케 접속됨 → 사냥터로 이동")
        if self._hunt_move(log):
            log("✅ 알비노 분지(포자림) 도착 · AUTO 켬")
            return True
        log("⚠ 사냥터 이동을 끝까지 못 함 → 1분 뒤 다시")
        return False

    def _tower_login(self, acc, log):
        """(지배의 탑) 서버 온라인 기다리기 → 본케 접속 (이미 켜져 있으면 그 창) — 사냥터 이동은 TowerRevive 가 함"""
        if not self._hunt_alive():
            h0 = self._hunt_title_hwnd()
            if h0:
                self._last_login_hwnd = h0
                log("본케(악몽) 창이 이미 켜져 있음 → 접속은 건너뛰고 그 창으로 진행")
        if not self._hunt_alive():
            t0 = time.time()
            waited = False
            last_note = 0
            while not self.stop_flag.is_set():
                st = self._server_online(True)
                if st:
                    break
                waited = True
                left = int(time.time() - t0)
                self.ui(lambda l=left: self.set_status(f"🗡 서버 기다리는 중 ({l // 60}분 {l % 60}초, F8 정지)", "#ffeaa7"))
                if time.time() - last_note >= 300:
                    last_note = time.time()
                    log(f"⏳ 서버 온라인 아님 ({left // 60}분째)" + (" · 접속기를 못 찾음" if st is None else ""))
                if not self._wait(30):
                    return False
            if self.stop_flag.is_set():
                return False
            if waited:
                log("✅ 서버 온라인 → 3분 뒤 본케 접속 (막 켜진 직후 로그인 실패 방지)")
                if not self._wait(180):
                    return False
            cfg = getattr(self, "_last_cfg", None) or {"game_keys": False, "step_gap": 0.5, "name_len": 8}
            ok = False
            for k in range(6):
                if self.stop_flag.is_set():
                    return False
                self._last_login_hwnd = None
                r = self._hunt_login(acc, cfg, log)
                if r and self._hunt_alive():
                    ok = True
                    break
                if r == "close":
                    self._hunt_close()
                self._close_new_client()
                self._dismiss_error_popups()
                log(f"본케 접속 {k + 1}번째 실패 → 1분 뒤 다시")
                if not self._wait(60):
                    return False
            if not ok:
                log("⚠ 본케 접속 6번 실패 → 1분 뒤 서버 확인부터 다시")
                return False
            log("✅ 본케 접속됨 → 사냥터로 이동")
        return True

    def _tower_spot(self, spot=None):
        """사냥터: '탑'(지배의 탑 정상) / '잊섬'(잊혀진 섬 동쪽) · 고르면 파일에 남겨서 업데이트로 다시 켜져도 같은 곳"""
        f = os.path.join(BASE_DIR, "사냥터.txt")
        if spot:
            try:
                open(f, "w", encoding="utf-8").write(spot)
            except Exception:
                pass
            return spot
        try:
            return open(f, encoding="utf-8").read().strip() or "탑"
        except Exception:
            return "탑"

    def start_tower(self, spot=None):
        spot = self._tower_spot(spot)
        if self.running:
            self.set_status("다른 작업이 돌고 있어요 → 정지(F8) 후 다시", "#ff7675")
            return
        if not self._hunt_account():
            self._ask_hunt_account()
            if not self._hunt_account():
                return
        self.stop_flag.clear()
        self.running = True
        self._hunting = self._reviving = self._towering = True
        self.set_status({"잊섬": "🏝 잊혀진 섬 동쪽", "마족": "👹 욕망의 동굴 입구", "라스타": "⚔ 라스타바드 중앙 광장 (3캐릭)"}.get(spot, "🗼 지배의 탑") + " 사냥 시작 (F8 정지)", "#55efc4")
        threading.Thread(target=self._tower_run, daemon=True).start()

    def _tower_run(self):
        """본케(악몽) 지배의 탑: 접속 끊기면 재접속 → 죽으면 재시작·복구·물약 → 포탈 C → 정상 → 걸어가서 AUTO (F8까지)"""
        log = self._srv_log
        try:
            from 부활복귀 import TowerEye, TowerRevive, IsleEye, IsleRevive, RastaEye, RastaRevive, ShadowEye, ShadowRevive, DesireEye, DesireRevive, Eye, P_JOY
            u = ctypes.windll.user32
            app = self
            acc = self._hunt_account()
            spot = self._tower_spot()
            isle = spot == "잊섬"
            shadow = spot == "마족"
            rasta = spot == "라스타"          # 본케도 부케처럼 침묵의 동굴 → 중앙 광장
            spot_name = "잊혀진 섬 동쪽" if isle else "욕망의 동굴 입구" if shadow else "라스타바드 중앙 광장" if rasta else "지배의 탑"
            eye = IsleEye(IMG_DIR) if isle else DesireEye(IMG_DIR) if shadow else RastaEye(IMG_DIR) if rasta else TowerEye(IMG_DIR)
            TowerRevive = IsleRevive if isle else DesireRevive if shadow else RastaRevive if rasta else TowerRevive
            area = {}
            last = {"st": "", "img": None}

            def raise_win():
                h = app._last_login_hwnd
                if u.IsIconic(h):
                    u.ShowWindow(h, 9)
                u.SetForegroundWindow(h)
                time.sleep(0.2)
                if u.GetForegroundWindow() != h:
                    # 창 여러 개를 번갈아 누르면 Windows가 창을 앞으로 못 가져옴 → 게임 안 첫 클릭은 '창 활성화'로만 먹히고 버튼이 안 눌림
                    # → 제목줄(게임 밖) 왼쪽을 한 번 눌러 창을 활성화한 다음 진짜 자리 클릭
                    try:
                        from ctypes import wintypes
                        r = wintypes.RECT()
                        u.GetWindowRect(h, ctypes.byref(r))
                        c = app._hunt_client()
                        if c and c[1] - r.top >= 12:
                            app._click(r.left + (r.right - r.left) // 4, r.top + (c[1] - r.top) // 2, 1)
                            time.sleep(0.25)
                    except Exception:
                        pass

            def at(p):
                c = app._hunt_client()
                if not c or c[2] < 300:
                    return None
                g = (0, 0, int(round(c[3] * 1020 / 574.0)), c[3])     # 게임 화면 = 창 왼쪽 위부터 16:9 (강화 매크로와 같은 기준)
                k = g[2] / 1020.0
                return int(c[0] + g[0] + p[0] * k), int(c[1] + g[1] + p[1] * k)

            def grab(sc):
                # 화면 읽기 전에 악몽 창을 맨 앞으로 (모니터 꺼서 창이 겹쳐도 읽게), 화면 밖이면 왼쪽 위로 (2초에 한 번)
                app._hunt_keep_front = True
                app._hunt_keep_visible()
                c = app._hunt_client()
                if not c or c[2] < 300:
                    return None
                im = np.array(sc.grab({"left": c[0], "top": c[1], "width": c[2], "height": c[3]}))[..., :3].copy()
                w = min(c[2], int(round(c[3] * 1020 / 574.0)))
                return im[:, :w].copy()

            class IO:
                def click(self, p):
                    if app.stop_flag.is_set():
                        return False
                    q = at(p)
                    if not q:
                        return False
                    raise_win()
                    app._click(q[0], q[1], 1)
                    return True

                def scroll(self, p, n):
                    q = at(p)
                    if q:
                        app.ms.position = q
                        time.sleep(0.1)
                        app.ms.scroll(0, n)

                def drag(self, a, b):
                    qa, qb = at(a), at(b)
                    if not qa or not qb:
                        return
                    raise_win()
                    app.ms.position = qa
                    time.sleep(0.15)
                    app.ms.press(mouse.Button.left)
                    for i in range(1, 9):
                        app.ms.position = (qa[0], int(qa[1] + (qb[1] - qa[1]) * i / 8))
                        time.sleep(0.05)
                    time.sleep(0.25)
                    app.ms.release(mouse.Button.left)

                def walk(self, d, sec):
                    """조이스틱을 d 방향으로 sec초 끌기"""
                    c = at(P_JOY)
                    if not c:
                        return
                    c2 = app._hunt_client()
                    r = int(85 * (c2[3] / 781.0)) if c2 else 85          # 조이스틱을 크게 끌어야 제대로 걸음
                    n = (d[0] ** 2 + d[1] ** 2) ** 0.5 or 1
                    tx, ty = int(c[0] + d[0] / n * r), int(c[1] + d[1] / n * r)
                    raise_win()
                    app.ms.position = c
                    time.sleep(0.1)
                    app.ms.press(mouse.Button.left)
                    time.sleep(0.15)
                    app.ms.position = ((c[0] + tx) // 2, (c[1] + ty) // 2)
                    time.sleep(0.05)
                    app.ms.position = (tx, ty)
                    end = time.time() + sec
                    while time.time() < end and not app.stop_flag.is_set():
                        time.sleep(0.05)
                    app.ms.release(mouse.Button.left)

                def key5(self):
                    # 시간 충전석: 30분마다 Q (한글 입력 상태여도 Q 키 자체로)
                    if app.stop_flag.is_set() or not at((10, 10)):
                        return False
                    raise_win()
                    app._tap(keyboard.KeyCode.from_vk(0x51))
                    time.sleep(0.3)
                    return True

                def esc(self):
                    if app.stop_flag.is_set() or not at((10, 10)):
                        return
                    raise_win()
                    app._tap(keyboard.Key.esc)
                    time.sleep(0.6)

                def grab(self):
                    with mss.mss() as sc2:
                        return grab(sc2)

                def shot_img(self, name, im):
                    try:
                        d = os.path.join(BASE_DIR, "막힘기록")
                        os.makedirs(d, exist_ok=True)
                        imwrite(os.path.join(d, time.strftime("탑_%m%d_%H%M%S_") + name + ".png"), im)
                    except Exception:
                        pass

                def log(self, m):
                    log(m)

                def status(self, m):
                    if m != last["st"]:
                        last["st"] = m
                        app.ui(lambda: app.set_status(m, "#55efc4"))

                def shot(self, name):
                    try:
                        d = os.path.join(BASE_DIR, "막힘기록")
                        os.makedirs(d, exist_ok=True)
                        old = sorted(f for f in os.listdir(d) if f.startswith("탑_"))
                        for f in old[:-49]:
                            os.remove(os.path.join(d, f))
                        imwrite(os.path.join(d, time.strftime("탑_%m%d_%H%M%S_") + name + ".png"), last["img"])
                    except Exception:
                        pass

            io = IO()
            rv = TowerRevive(eye, io)
            rv.stage = "recover"

            # ⚔ 부케 2개: 같은 루프에서 본케 다음에 한 창씩 (창마다 따로 기억)
            class SubIO(IO):
                def __init__(self, n):
                    self.n = n

                # 부케도 Q가 시간 충전석 → 본케와 같은 IO.key5 (지금 차례인 부케 창에 Q) · 30분마다 (1/3 요청)

                def log(self, m):
                    log(f"[부케{self.n}] {m}")

                def status(self, m):
                    pass

                def shot_img(self, name, im):
                    IO.shot_img(self, f"부케{self.n}_{name}", im)

                def shot(self, name):
                    im = sub_last.get(self.n)
                    if im is not None:
                        IO.shot_img(self, f"부케{self.n}_{name}", im)

            subs = {}                              # hwnd → {"n", "eye", "io", "rv"}
            sub_last = {}
            sub_scan = {"t": 0.0, "hs": []}
            app._hunt_tops = set()

            def top(h):
                app._hunt_only_top(h)                             # 지금 읽고 누르는 창만 맨 위 (나머지는 내려서 안 부딪치게)

            def sub_tick(sc):
                if not app._sub_on():
                    return
                if time.time() - sub_scan["t"] > 30:
                    sub_scan["t"] = time.time()
                    hs = app._sub_hwnds()
                    if hs != sub_scan["hs"]:
                        log(f"⚔ 부케 창 {len(hs)}개 찾음 → 라스타바드 중앙 광장 사냥")
                    sub_scan["hs"] = hs
                    for h in hs:
                        if app._sub_fit(h):
                            log("⚔ 부케 창이 작아서 800x450으로 키움")
                main_h = app._last_login_hwnd
                try:
                    for i, h in enumerate(sub_scan["hs"]):
                        if app.stop_flag.is_set() or not u.IsWindow(h):
                            continue
                        stt = subs.get(h)
                        if stt is None:
                            e2 = RastaEye(IMG_DIR)
                            io2 = SubIO(i + 1)
                            r2 = RastaRevive(e2, io2)
                            r2.stage = "recover"
                            stt = subs[h] = {"eye": e2, "io": io2, "rv": r2}
                        app._last_login_hwnd = h
                        top(h)
                        time.sleep(0.25)
                        im = grab(sc)
                        if im is None:
                            continue
                        sub_last[stt["io"].n] = im
                        stt["rv"].tick(im)
                        if getattr(stt["rv"], "reset_req", False):
                            stt["rv"] = RastaRevive(stt["eye"], stt["io"])
                            stt["rv"].stage = "recover"
                finally:
                    app._last_login_hwnd = main_h
                    if sub_scan["hs"] and main_h:
                        top(main_h)               # 본케 창을 다시 맨 위로
            log(("🏝 " if isle else "👹 " if shadow else "⚔ " if rasta else "🗼 ") + f"{spot_name} 사냥 시작: 악몽 창 (F8 누를 때까지)")
            prog = {"t": time.time(), "scr": "-", "beat": time.time(), "noimg": None, "other": None, "said": set()}
            me_tid = threading.get_ident()
            run_id = object()
            self._tower_run_id = run_id

            def watchdog():
                """사냥 루프가 멈춰 있으면: 3분 → 어디서 멈췄는지 기록 · 10분 → 매크로를 다시 켜서 탑 사냥 이어서"""
                said = False
                while getattr(app, "_tower_run_id", None) is run_id and not app.stop_flag.is_set():
                    time.sleep(10)
                    idle = time.time() - prog["t"]
                    if idle < 180 or prog.get("login"):
                        said = False
                        continue
                    if not said:
                        said = True
                        try:
                            import traceback
                            fr = sys._current_frames().get(me_tid)
                            st = "".join(traceback.format_stack(fr)[-6:]) if fr else "(스레드 없음)"
                        except Exception as e:
                            st = str(e)
                        log(f"🐶 감시자: 사냥 루프가 {int(idle)}초째 멈춤 → 멈춘 곳 기록")
                        try:
                            with open(os.path.join(BASE_DIR, "막힘기록", time.strftime("탑_%m%d_%H%M%S_루프멈춤.txt")),
                                      "w", encoding="utf-8") as fp:
                                fp.write(st)
                        except Exception:
                            pass
                    if idle >= 600:
                        log("🐶 감시자: 10분째 멈춤 → 매크로를 다시 켜서 탑 사냥 이어서")
                        args = [sys.executable, os.path.abspath(__file__)]
                        if getattr(app, "cur_path", None):
                            args.append(app.cur_path)
                        args.append("--tower")
                        app.ui(lambda: app._restart(args))
                        return

            threading.Thread(target=watchdog, daemon=True).start()

            def beat(img):
                """5분마다 상태 한 줄 + 이상한 상태는 한 번씩 기록"""
                now_t = time.time()
                win = self._hunt_title_hwnd() is not None
                if img is None:
                    prog["noimg"] = prog["noimg"] or now_t
                    if now_t - prog["noimg"] >= 60 and "noimg" not in prog["said"]:
                        prog["said"].add("noimg")
                        log(f"⚠ 1분째 악몽 창 화면을 못 읽음 (창 {'있음' if win else '없음'}) → 창 확인 계속")
                else:
                    prog["noimg"] = None
                    prog["said"].discard("noimg")
                if prog["scr"] == "other":
                    prog["other"] = prog["other"] or now_t
                    if now_t - prog["other"] >= 60 and "other" not in prog["said"] and img is not None:
                        prog["said"].add("other")
                        io.shot_img("모르는화면_1분", img)
                        log("⚠ 1분째 모르는 화면 → 화면을 막힘기록에 저장")
                else:
                    prog["other"] = None
                    prog["said"].discard("other")
                if now_t - prog["beat"] < 300:
                    return
                prog["beat"] = now_t
                extra = ""
                if img is not None:
                    try:
                        f = Eye.norm(img)
                        extra = f" · HP {'80%↑' if eye.hp_ok(f) else '낮음'} · AUTO {eye.auto(f)}"
                    except Exception:
                        pass
                log(f"💓 상태: 창 {'있음' if win else '없음'} · 화면 {prog['scr']} · 단계 {getattr(rv, 'stage', '-')}{extra}")

            with mss.mss() as sc:
                while not self.stop_flag.is_set():
                    prog["t"] = time.time()
                    if not self._hunt_alive() or self._hunt_title_hwnd() is None:
                        self._last_login_hwnd = self._hunt_title_hwnd()
                        if not self._hunt_alive():
                            log("🔌 악몽 창이 없음 → 서버 확인 → 본케 접속")
                            prog["login"] = True               # 접속(서버 기다림 포함)은 오래 걸려도 감시자가 끼어들지 않음
                            try:
                                ok = self._tower_login(acc, log)
                            finally:
                                prog["login"] = False
                                prog["t"] = time.time()
                            if not ok:
                                if not self._wait(60):
                                    break
                                continue
                            rv = TowerRevive(eye, io)
                            area.clear()
                    try:
                        dc = self._disconnect_seen()
                    except Exception:
                        dc = False
                    if dc:
                        log("🔌 '접속이 끊겼습니다' → 악몽 창 끄고 다시 접속")
                        self._hunt_close()
                        self._dismiss_error_popups()
                        continue
                    img = grab(sc)
                    if img is not None:
                        last["img"] = img
                        prog["scr"] = rv.tick(img)
                        if getattr(rv, "reset_req", False):
                            rv = TowerRevive(eye, io)
                            rv.stage = "recover"
                    beat(img)
                    sub_tick(sc)
                    if not self._wait(0.8):
                        break
            log(f"■ {spot_name} 사냥 멈춤 (죽음 {rv.death_total}번, 복구 다이아 {rv.dia}개)")
        except Exception as e:
            log(f"⚠ 지배의 탑 오류: {e}"[:300])
        finally:
            self._hunt_keep_front = False
            self._hunt_untop()
            self._tower_run_id = None
            self.running = False
            self._hunting = self._reviving = self._towering = False
            self.ui(lambda: self.set_status("정지됨", "#dfe6e9"))

    def _hunt_title_hwnd(self):
        """제목에 '악몽'이 들어간 리니지M 창 (본케가 이미 게임 안에 있을 때)"""
        if sys.platform != "win32":
            return None
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            found = []

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def cb(h, _l):
                n = u.GetWindowTextLengthW(h)
                if n and u.IsWindowVisible(h):
                    b = ctypes.create_unicode_buffer(n + 1)
                    u.GetWindowTextW(h, b, n + 1)
                    if b.value.startswith("리니지M") and "악몽" in b.value:
                        found.append(h)
                return True
            u.EnumWindows(cb, 0)
            return found[0] if found else None
        except Exception:
            return None

    def _hunt_close(self):
        h = getattr(self, "_last_login_hwnd", None)
        if h and sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.user32.PostMessageW(h, 0x0010, 0, 0)     # WM_CLOSE
            except Exception:
                pass
        self._last_login_hwnd = None

    def _hunt_only_top(self, h):
        """창 여러 개(본케·부케)가 서로 '항상 위'를 다투지 않게: 지금 차례인 창 하나만 맨 위, 나머지는 '항상 위' 풀기"""
        if sys.platform != "win32" or not h:
            return
        try:
            import ctypes
            u = ctypes.windll.user32
            tops = getattr(self, "_hunt_tops", None)
            if tops is None:
                tops = self._hunt_tops = set()
            for x in list(tops):
                if x != h:
                    u.SetWindowPos(x, -2, 0, 0, 0, 0, 0x0013)      # HWND_NOTOPMOST
                    tops.discard(x)
            u.SetWindowPos(h, -1, 0, 0, 0, 0, 0x0013)              # HWND_TOPMOST, NOMOVE|NOSIZE|NOACTIVATE
            tops.add(h)
        except Exception:
            pass

    def _hunt_untop(self):
        """사냥 멈출 때 본케·부케 창 '항상 위' 풀기"""
        hs = set(getattr(self, "_hunt_tops", set()))
        h = getattr(self, "_hunt_topmost", None)
        if h:
            hs.add(h)
        self._hunt_topmost = None
        self._hunt_tops = set()
        if sys.platform == "win32":
            for h in hs:
                try:
                    import ctypes
                    ctypes.windll.user32.SetWindowPos(h, -2, 0, 0, 0, 0, 0x0013)    # HWND_NOTOPMOST
                except Exception:
                    pass

    # ---------- ⚔ 부케 2개: 침묵의 동굴 → 라스타바드 중앙 광장 (본케 사냥과 같은 루프에서 번갈아) ----------
    def _sub_on(self):
        try:
            return open(os.path.join(BASE_DIR, "부케사냥.txt"), encoding="utf-8").read().strip() == "켬"
        except Exception:
            return False

    def _sub_toggle(self):
        on = not self._sub_on()
        try:
            open(os.path.join(BASE_DIR, "부케사냥.txt"), "w", encoding="utf-8").write("켬" if on else "끔")
        except Exception:
            pass
        try:
            self.sub_btn.config(text="⚔ 부케 " + ("켬" if on else "끔"))
        except Exception:
            pass
        self.set_status("⚔ 부케 2개 라스타바드 중앙 광장 사냥 " + ("켬 → 본케 사냥(탑/잊섬)과 같이 돌아요" if on else "끔"), "#55efc4")

    def _sub_hwnds(self):
        """본케(제목에 '악몽')가 아닌 리니지M 창들 = 부케 (화면 왼쪽 → 오른쪽 순서)"""
        if sys.platform != "win32":
            return []
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            found = []

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def cb(h, _l):
                n = u.GetWindowTextLengthW(h)
                if n and u.IsWindowVisible(h):
                    b = ctypes.create_unicode_buffer(n + 1)
                    u.GetWindowTextW(h, b, n + 1)
                    if b.value.startswith("리니지M") and "악몽" not in b.value:
                        r = wintypes.RECT()
                        u.GetWindowRect(h, ctypes.byref(r))
                        found.append((r.left, r.top, h))
                return True
            u.EnumWindows(cb, 0)
            return [h for _x, _y, h in sorted(found)][:2]
        except Exception:
            return []

    def _sub_fit(self, h):
        """부케 창이 너무 작으면(게임 화면 가로 760 아래) 800x450으로 키움 · 글자가 작으면 그림을 못 찾음"""
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            c, r = wintypes.RECT(), wintypes.RECT()
            u.GetClientRect(h, ctypes.byref(c))
            u.GetWindowRect(h, ctypes.byref(r))
            cw, ch = c.right - c.left, c.bottom - c.top
            if cw >= 760 or cw <= 0:
                return False
            bw, bh = (r.right - r.left) - cw, (r.bottom - r.top) - ch
            u.SetWindowPos(h, 0, 0, 0, 800 + bw, 450 + bh, 0x0016)      # NOMOVE|NOZORDER|NOACTIVATE
            return True
        except Exception:
            return False

    def _hunt_front(self):
        h = getattr(self, "_last_login_hwnd", None)
        if h and sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.user32.ShowWindow(h, 9)
                ctypes.windll.user32.SetForegroundWindow(h)
            except Exception:
                pass

    def _hunt_login(self, acc, cfg, log):
        """본케 접속: 접속기 로그인(시나리오2 앞부분 그대로) → 새 게임 창 잡기 →
        '화면을 터치해 주세요' 터치 → 입장하기 → 입장 애니메이션 넘기기
        · 창 크기는 바꾸지 않음 (어떤 크기든 그 크기에 맞춰 그림을 찾음)
        · 반환: True 성공 / False 실패 / "close" 창은 떴는데 진행 못 함 → 창 닫고 다시"""
        with open(os.path.join(BASE_DIR, "시나리오2.json"), encoding="utf-8") as f:
            raw = json.load(f)["steps"]
        steps = []
        for st in raw:
            st = dict(st)
            st.pop("only_if", None)
            if st.get("type") == "click_pos":
                st["launcher_rel"] = True
            steps.append(st)
            if st.get("image") == "s2_loginfail.png":        # 로그인 결과 확인까지만 (그 뒤는 아래에서 직접)
                break
        last = [x for x in steps if x.get("launcher_rel")]
        if last:
            last[-1]["snap_before"] = True
        templates = {}
        for st in steps:
            for _, fn, _ in step_images(st):
                if fn and fn not in templates and img_exists(fn):
                    templates[fn] = imread_gray(img_path(fn))
        self._client_hwnd = None
        self._new_client_hwnd = None
        self._pre_hwnds = None
        self._launcher_off_now()
        pre = None
        for st in steps:
            if self.stop_flag.is_set():
                return False
            sd = dict(st)
            if sd.get("snap_before"):
                pre = set(self._list_lineage_hwnds())
                sd.pop("snap_before")
            r = self._run_step(sd, templates, cfg, acc)
            if r == "retry" and sd.get("_err_hit") == "s2_이미실행.png":
                h0 = self._hunt_title_hwnd()
                if h0:
                    self._last_login_hwnd = h0
                    log("본케가 이미 실행 중 → 그 창으로 진행")
                    return True
                log("본케 계정이 이미 실행 중이라는데 '악몽' 창을 못 찾음")
                return False
            if r is not True:
                log(f"본케 로그인 실패 ({st.get('memo') or st.get('image')}): {r}"[:200])
                return False
            time.sleep(cfg.get("step_gap", 0.5))
        self._pre_hwnds = None
        self._client_hwnd = None
        pre = pre or set()
        # 새로 뜬 게임 창 잡기 (최대 3분: 로딩이 길 수 있음)
        log("본케 게임 창 뜨기 기다림")
        end = time.time() + 180
        while time.time() < end and not self.stop_flag.is_set():
            new = [h for h in self._list_lineage_hwnds() if h not in pre]
            if new:
                self._last_login_hwnd = new[0]
                break
            time.sleep(1.0)
        if not self._hunt_alive():
            log("본케 게임 창이 3분 동안 안 뜸")
            return False
        c = self._hunt_client()
        log(f"본케 게임 창 잡음 (게임 화면 {c[2] if c else '?'}x{c[3] if c else '?'})")
        S2 = 800        # s2_ 그림을 딴 게임 화면 가로
        wide = (0.85, 0.9, 0.95, 1.0, 1.05, 1.1, 1.15, 1.2)
        # '화면을 터치해 주세요' → 터치, 캐릭터 선택 '입장하기' 보이면 → 누름 (최대 3분)
        entered = False
        last_touch = 0
        end = time.time() + 180
        while time.time() < end and not self.stop_flag.is_set():
            if not self._hunt_alive():
                log("본케 게임 창이 꺼짐")
                return False
            p = self._hunt_find("s2_enter.png", 0.82, None, S2, wide)
            if p:
                self._hunt_front()
                time.sleep(0.2)
                self._click(p[0], p[1], 1)
                log("▶ 입장하기 (선택돼 있는 캐릭터 = 악몽)")
                entered = True
                break
            tp = (self._hunt_find("s2_touch.png", 0.75, None, S2, wide)
                  or self._hunt_find("s2_touch2.png", 0.75, None, S2, wide))
            if tp and time.time() - last_touch > 4:
                c = self._hunt_client()
                self._hunt_front()
                time.sleep(0.2)
                self._click(c[0] + c[2] // 2, c[1] + int(c[3] * 0.75), 1)
                last_touch = time.time()
                log("▶ '화면을 터치해 주세요' → 터치")
            time.sleep(1.0)
        if not entered:
            try:
                c = self._hunt_client()
                with mss.mss() as sc:
                    im = np.array(sc.grab({"left": c[0], "top": c[1], "width": c[2], "height": c[3]}))
                d = os.path.join(BASE_DIR, "막힘기록")
                os.makedirs(d, exist_ok=True)
                fn = os.path.join(d, time.strftime("%m%d_%H%M%S") + "_본케_입장하기못찾음.png")
                cv2.imencode(".png", im[..., :3])[1].tofile(fn)
                log(f"  화면 저장: 막힘기록\\{os.path.basename(fn)}")
            except Exception:
                pass
            log("⚠ 3분 동안 '입장하기'가 안 보임 → 창 닫고 다시")
            return "close"
        # 입장 애니메이션 넘기기: 게임 화면(AUTO 버튼)이 보일 때까지 맨 왼쪽 위 구석 클릭
        time.sleep(6.0)
        end = time.time() + 60
        while time.time() < end and not self.stop_flag.is_set():
            if self._hunt_find("본_AUTO.png", 0.7, (1100, 550, 1300, 720)):
                log("✅ 게임 화면 들어옴")
                time.sleep(1.5)
                return True
            c = self._hunt_client()
            if c:
                self._hunt_front()
                self._click(c[0] + 4, c[1] + 4, 1)
            time.sleep(2.0)
        log("게임 화면 확인은 못 했지만 그대로 사냥터 이동 시도")
        return True

    def _hunt_client(self):
        """본케 게임 화면(테두리·제목줄 뺀 곳) 왼쪽 위 x,y 와 가로·세로"""
        h = getattr(self, "_last_login_hwnd", None)
        if not h or sys.platform != "win32":
            return None
        try:
            import ctypes
            from ctypes import wintypes
            r = wintypes.RECT()
            pt = wintypes.POINT(0, 0)
            if not ctypes.windll.user32.GetClientRect(h, ctypes.byref(r)):
                return None
            ctypes.windll.user32.ClientToScreen(h, ctypes.byref(pt))
            return pt.x, pt.y, r.right - r.left, r.bottom - r.top
        except Exception:
            return None

    def _hunt_keep_visible(self):
        """본케 사냥 중에만: 화면 읽기 전에 본케 창을 맨 앞으로 (다른 창이 덮고 있으면 엉뚱하게 읽음),
        창이 화면 밖으로 나가 있으면(모니터 꺼서 배치가 바뀜 등) 왼쪽 위로 옮김. 2초에 한 번만."""
        if not getattr(self, "_hunt_keep_front", False) or sys.platform != "win32":
            return
        now = time.perf_counter()
        if now - getattr(self, "_hunt_front_t", 0) < 2.0:
            return
        self._hunt_front_t = now
        h = getattr(self, "_last_login_hwnd", None)
        if not h:
            return
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            if u.GetForegroundWindow() != h or u.IsIconic(h):
                self._hunt_front()
                # 다른 프로그램(Claude 앱 등)을 쓰는 중이면 Windows가 맨 앞으로 못 가져오게 막음
                # → '항상 위'로 띄워서 덮이지 않게 (화면 읽기·클릭 모두 본케 창에) · 사냥 멈추면 풀림
                self._hunt_only_top(h)
                self._hunt_topmost = h
                time.sleep(0.3)
            c = self._hunt_client()
            if not c:
                return
            vx, vy = u.GetSystemMetrics(76), u.GetSystemMetrics(77)            # 모든 모니터를 합친 화면
            vw, vh = u.GetSystemMetrics(78), u.GetSystemMetrics(79)
            if c[0] < vx or c[1] < vy or c[0] + c[2] > vx + vw or c[1] + c[3] > vy + vh:
                r = wintypes.RECT()
                u.GetWindowRect(h, ctypes.byref(r))
                u.MoveWindow(h, 0, 0, r.right - r.left, r.bottom - r.top, True)
                time.sleep(0.5)
                self._srv_log("🖥 본케 창이 화면 밖으로 나가 있음 → 화면 왼쪽 위로 옮김")
        except Exception:
            pass

    def _hunt_find(self, name, thr=0.8, box=None, ref=None, facs=(1.0, 0.97, 1.03, 0.94, 1.06)):
        """그림을 본케 화면에서 찾기 (창 크기에 맞춰 크기 바꿔서). box = ref(기본 1461) 기준 (x0,y0,x1,y1)"""
        self._hunt_keep_visible()
        c = self._hunt_client()
        if not c or not img_exists(name):
            return None
        x0, y0, w, hh = c
        k = w / float(ref or self.HUNT_REF_W)
        t = cv2.imdecode(np.fromfile(os.path.join(IMG_DIR, name), np.uint8), cv2.IMREAD_GRAYSCALE)
        if box:
            rect = (int(x0 + box[0] * k), int(y0 + box[1] * k), int(x0 + box[2] * k), int(y0 + box[3] * k))
        else:
            rect = (x0, y0, x0 + w, y0 + hh)
        best = None
        for f in facs:
            tt = cv2.resize(t, None, fx=k * f, fy=k * f, interpolation=cv2.INTER_AREA if k * f < 1 else cv2.INTER_LINEAR)
            x, y, v = find_best_for_window(tt, 0.3, rect, None, strict=True)
            if x is not None and (best is None or v > best[2]):
                best = (x, y, v)
        return (best[0], best[1]) if best and best[2] >= thr else None

    def _hunt_at(self, rx, ry):
        """1461 기준 자리 → 화면 좌표"""
        c = self._hunt_client()
        if not c:
            return None
        k = c[2] / float(self.HUNT_REF_W)
        return int(c[0] + rx * k), int(c[1] + ry * k)

    def _hunt_wait(self, name, sec, thr=0.8, box=None):
        end = time.perf_counter() + sec
        while time.perf_counter() < end and not self.stop_flag.is_set():
            p = self._hunt_find(name, thr, box)
            if p:
                return p
            time.sleep(0.4)
        return None

    def _hunt_move(self, log):
        if not self._hunt_client():
            log("⚠ 본케 게임 창을 못 찾음")
            return False
        self._new_client_hwnd = self._last_login_hwnd
        for _try in range(3):
            if self.stop_flag.is_set():
                return False
            # 이미 도착해 있으면 AUTO만
            if self._hunt_find("본_알비노분지.png", 0.74, (1250, 240, 1461, 300)):
                log("이미 알비노 분지 → AUTO만 확인")
                break
            # ① 미니맵 → 지도
            if not self._hunt_find("본_지도제목.png", 0.85, (1100, 0, 1461, 100)):
                p = self._hunt_at(1350, 180)
                self._click(p[0], p[1], 1)
                log("▶ 미니맵 클릭 → 지도 열기")
                if not self._hunt_wait("본_지도제목.png", 6, 0.85, (1100, 0, 1461, 100)):
                    log("  지도가 안 열림 → 다시")
                    try:
                        self._tap(keyboard.Key.esc)
                    except Exception:
                        pass
                    time.sleep(1.0)
                    continue
            # ② 하딘의 텔레포트 탭
            # (켜진 탭·꺼진 탭 그림이 밝기만 달라서 구별이 안 됨 → 항상 누름. 이미 켜져 있어도 문제없음)
            self._hunt_front()
            p = self._hunt_find("본_하딘탭.png", 0.75, (550, 95, 800, 150)) or self._hunt_at(675, 121)
            self._click(p[0], p[1], 1)
            log("▶ 하딘의 텔레포트 탭")
            time.sleep(1.5)
            # ③ 알비노 분지 (포자림) 고르기: 즐겨찾기 목록 → 칸을 하나씩 눌러 위쪽 제목이 '알비노 분지 (포자림)'인지 확인
            found = bool(self._hunt_find("본_포자림제목.png", 0.85, (300, 160, 800, 230)))
            if not found:
                p = self._hunt_find("본_즐겨찾기목록.png", 0.75, (0, 700, 300, 800)) or self._hunt_at(152, 750)
                self._click(p[0], p[1], 1)
                log("▶ 즐겨찾기 목록 보기")
                time.sleep(1.5)
            for page in range(5):
                if found or self.stop_flag.is_set():
                    break
                for sy in (251, 336, 421, 506, 591, 676):
                    p = self._hunt_at(150, sy)
                    self._click(p[0], p[1], 1)
                    time.sleep(0.8)
                    if self._hunt_find("본_포자림제목.png", 0.85, (300, 160, 800, 230)):
                        found = True
                        log(f"▶ 목록에서 '알비노 분지 (포자림)' 고름")
                        break
                if not found:
                    a, b = self._hunt_at(150, 650), self._hunt_at(150, 230)   # 목록을 위로 끌어서 다음 칸들
                    self.ms.position = a
                    time.sleep(0.1)
                    self.ms.press(mouse.Button.left)
                    for i in range(1, 11):
                        self.ms.position = (a[0], int(a[1] + (b[1] - a[1]) * i / 10))
                        time.sleep(0.03)
                    self.ms.release(mouse.Button.left)
                    time.sleep(0.8)
            if not found:
                log("  '알비노 분지 (포자림)'을 목록에서 못 찾음 → 지도 닫고 다시")
                p = self._hunt_at(1410, 51)
                self._click(p[0], p[1], 1)
                time.sleep(1.0)
                continue
            # ④ 이동하기
            p = self._hunt_find("본_이동하기.png", 0.8, (1000, 690, 1461, 800)) or self._hunt_at(1209, 749)
            self._click(p[0], p[1], 1)
            log("▶ 이동하기")
            if self._hunt_wait("본_알비노분지.png", 30, 0.74, (1250, 240, 1461, 300)):
                break
            log("  도착 확인이 안 됨 → 다시")
        else:
            return False
        # ⑤ AUTO: 꺼져 있으면(검은 바탕) 눌러서 켜짐(주황색) 확인
        time.sleep(2.0)
        return self._hunt_auto(log)

    def _hunt_auto_pos(self):
        return self._hunt_find("본_AUTO.png", 0.7, (1100, 550, 1300, 720)) or self._hunt_at(1203, 636)

    def _hunt_auto_on(self, p=None):
        """AUTO 버튼이 주황색(켜짐)인지: 버튼 둘레 주황색 점 비율로 판단 (꺼짐 = 검은 바탕 0%, 켜짐 ≈ 15%)"""
        c = self._hunt_client()
        if not c:
            return False
        p = p or self._hunt_auto_pos()
        r = max(12, int(30 * c[2] / float(self.HUNT_REF_W)))
        try:
            with mss.mss() as sc:
                im = np.array(sc.grab({"left": int(p[0]) - r, "top": int(p[1]) - r, "width": 2 * r, "height": 2 * r}))
            b, g, rr = im[..., 0].astype(int), im[..., 1].astype(int), im[..., 2].astype(int)
            m = (rr > 170) & (g > 60) & (g < 210) & (b < 120) & (rr - b > 90)
            return float(m.mean()) >= 0.05
        except Exception:
            return False

    def _hunt_auto(self, log, quiet=False):
        """AUTO 꺼져 있으면 눌러서 켜기 → 켜짐(주황) 확인. 안 켜지면 최대 4번 다시 누름"""
        for k in range(5):
            if self.stop_flag.is_set():
                return False
            p = self._hunt_auto_pos()
            if self._hunt_auto_on(p):
                if k or not quiet:
                    log("✅ AUTO 켜짐 (주황색)")
                return True
            if k == 4:
                break
            self._hunt_front()
            time.sleep(0.2)
            self._click(p[0], p[1], 1)
            log("▶ AUTO 꺼져 있음 (검은 바탕) → 누름")
            time.sleep(1.5)
        log("⚠ AUTO를 5번 눌렀는데 주황색이 안 됨")
        return False

    # ===================== 강화 매크로 =====================
    # 좌표는 강_*.png 를 딴 게임 화면(세로 781) 기준. 버튼은 그림으로 찾고, 그림 옆 버튼은 '찾은 그림 + 거리×배율'로 누름
    ENH_KEYS = {"7": (567, 218), "8": (651, 218), "9": (736, 218), "del": (820, 218),
                "4": (567, 310), "5": (651, 310), "6": (736, 310), "MAX": (820, 310),
                "1": (567, 403), "2": (651, 403), "3": (736, 403), "0": (820, 403), "ok": (787, 602)}

    def start_enhance(self):
        if self.running:
            self.set_status("다른 작업이 돌고 있어요 → 정지(F8) 후 다시", "#ff7675")
            return
        self.stop_flag.clear()
        self.running = True
        self._hunting = True          # 업데이트·서버 감시가 게임 창을 끄지 않게
        self.set_status("⚒ 강화 매크로 시작 (F8 정지)", "#55efc4")
        threading.Thread(target=self._enh_run, daemon=True).start()

    def _enh_setup(self):
        h = self._hunt_title_hwnd()
        if not h:
            return False
        self._last_login_hwnd = h
        self._enh_k = getattr(self, "_enh_k", None)
        return True

    def _enh_shot(self):
        """본케 게임 화면 → (bgr, 회색, 왼쪽위 x, y)"""
        c = self._hunt_client()
        if not c:
            return None
        with mss.mss() as sc:
            im = np.array(sc.grab({"left": c[0], "top": c[1], "width": c[2], "height": c[3]}))[:, :, :3]
        return im, cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), c[0], c[1]

    def _enh_find(self, name, thr=0.8, area=None, anchor=None, shot=None, scale=1.0):
        """그림 찾기 → 화면 좌표 (x, y) 또는 None.
        area: anchor(화면 좌표, 기준 그림 자리) 기준 (dx0, dy0, dx1, dy1) — 기준 화면 크기로 적음"""
        s = shot or self._enh_shot()
        if not s:
            return None
        im, g, ox, oy = s
        k = self._enh_k
        ar = None
        if area and anchor and k:
            ar = (anchor[0] - ox + area[0] * k, anchor[1] - oy + area[1] * k,
                  anchor[0] - ox + area[2] * k, anchor[1] - oy + area[3] * k)
        if k:
            best = max((enh_match(g, name, k * f * scale, ar) + (k * f,) for f in (1.0, 0.98, 1.02)), key=lambda r: r[2])
        else:      # 처음 한 번: 배율 찾기 → 찾았으면 그 배율로 다시
            if self._enh_calib(g):
                return self._enh_find(name, thr, area, anchor, s, scale)
            return None
        if best[0] is None or best[2] < thr:
            return None
        return ox + best[0], oy + best[1]

    def _enh_calib(self, g):
        """화면 배율: 게임 화면 세로 ÷ 781 을 기본으로, 보이는 그림이 있으면 그 근처(±5%)에서 잘게 맞춤
        (넓게 찾으면 엉뚱한 그림에 맞아 배율이 틀어져서 아무것도 못 찾게 됨)"""
        k0 = g.shape[0] / float(ENH_REF_H)
        for n in ("강_소지품표시.png", "강_단계선택.png", "강_다중탭.png", "강_모두확인.png", "강_제작제목.png", "강_소지품X.png", "강_가방.png"):
            best = max((enh_match(g, n, k0 * f) + (k0 * f,) for f in np.arange(0.95, 1.051, 0.005)), key=lambda r: r[2])
            if best[2] >= 0.88:
                self._enh_k = best[3]
                return True
        self._enh_k = k0
        return True

    def _enh_wait(self, name, sec, thr=0.8, area=None, anchor=None):
        end = time.perf_counter() + sec
        while not self.stop_flag.is_set():
            p = self._enh_find(name, thr, area, anchor)
            if p or time.perf_counter() > end:
                return p
            time.sleep(0.25)
        return None

    def _enh_at(self, anchor, ref_anchor, ref_pt):
        """찾은 그림 자리(anchor) + (기준 화면에서 버튼까지 거리) × 배율"""
        k = self._enh_k or 1.0
        return int(anchor[0] + (ref_pt[0] - ref_anchor[0]) * k), int(anchor[1] + (ref_pt[1] - ref_anchor[1]) * k)

    def _enh_click(self, p, n=1, gap=0.35):
        self._hunt_front()
        self._click(p[0], p[1], n)
        return self._wait(gap)

    def _enh_hold(self, p, sec=1.3):
        self._hunt_front()
        self.ms.position = (p[0], p[1])
        time.sleep(0.1)
        self.ms.press(mouse.Button.left)
        time.sleep(sec)
        self.ms.release(mouse.Button.left)

    def _enh_px(self, p):
        """화면 한 점 색 (b, g, r) — 3×3 평균"""
        with mss.mss() as sc:
            im = np.array(sc.grab({"left": int(p[0]) - 1, "top": int(p[1]) - 1, "width": 3, "height": 3}))[:, :, :3]
        b, g, r = im.reshape(-1, 3).mean(axis=0)
        return b, g, r

    # --- 소지품 ---
    INV_X = (1333, 124)          # 소지품 창 X (기준 화면) — 강화창·정보창 X 도 같은 자리
    INV_GRID = (-703, 36, 17, 411)       # X 기준 소지품 칸 범위
    INV_BTN = (1149, 42)         # 화면 위쪽 소지품(가방 %) 버튼

    def _enh_inv_open(self, log):
        """소지품이 열려 있으면 X 자리, 아니면 가방 버튼 눌러 열기"""
        for i in range(4):
            x = self._enh_find("강_소지품X.png", 0.8)
            if x and self._enh_find("강_소지품표시.png", 0.8, (-460, -24, -340, 24), x):     # 검색창 '초기화' = 소지품 창
                return x
            if x:          # 다른 창(강화창 등)이 열려 있음 → 닫기
                self._enh_click(x, 1, 0.8)
                continue
            c = self._hunt_client()
            if not c:
                return None
            k = self._enh_k or c[3] / float(ENH_REF_H)
            bag = self._enh_find("강_가방.png", 0.85)
            self._enh_click(bag or (int(c[0] + self.INV_BTN[0] * k), int(c[1] + self.INV_BTN[1] * k)), 1, 1.2)
        log("⚠ 소지품 창을 못 열었어요")
        return None

    def _enh_count(self, x):
        k = self._enh_k or 1.0
        with mss.mss() as sc:
            im = np.array(sc.grab({"left": int(x[0] - 110 * k), "top": int(x[1] + 402 * k),
                                   "width": int(140 * k), "height": int(56 * k)}))[:, :, :3]
        n = enh_read_count(im, k)
        if n is None:      # 못 읽으면 그 부분 그림을 남김 (원인 확인용)
            try:
                cv2.imencode(".png", np.ascontiguousarray(im))[1].tofile(os.path.join(BASE_DIR, "강화_칸수못읽음.png"))
                s = self._enh_shot()
                if s:
                    cv2.imencode(".png", s[0])[1].tofile(os.path.join(BASE_DIR, "강화_칸수못읽음_전체.png"))
                self._srv_log(f"   (칸 수 자리: X={x} 배율={k:.3f})")
            except Exception:
                pass
        return n

    def _enh_choice_open(self, log, x):
        """화룡의 수정 상자가 없을 때: Choice 상자 더블클릭 → 맨 마지막(화룡의 수정 상자) → 직접입력 → 999 → 확인 → 모두 확인.
        x = 소지품 X 자리. → True 상자 받음 / False 못 함(Choice 상자도 없음 등)"""
        k = self._enh_k or 1.0
        c = self._enh_find("강_초이스상자.png", 0.8, self.INV_GRID, x)
        if not c:      # 소지품 맨 위로 올려서 한 번 더
            self._hunt_front()
            self.ms.position = (int(x[0] - 340 * k), int(x[1] + 220 * k))
            time.sleep(0.2)
            for _ in range(15):
                self.ms.scroll(0, 1)
                time.sleep(0.08)
            time.sleep(0.8)
            c = self._enh_find("강_초이스상자.png", 0.8, self.INV_GRID, x)
        if not c:
            log("⛔ 화룡의 수정 상자도 Choice 상자도 소지품에 없어요")
            return False
        T = (693, 184)       # 기준 화면: '원하는 보상을 선택해 주세요.' 제목 가운데
        t = None
        for _ in range(2):
            self._enh_click(c, 1, 0.35)          # 더블클릭 (너무 빠르면 씹혀서 0.35초 간격)
            self._enh_click(c, 1, 0.3)
            t = self._enh_wait("강_초이스제목.png", 5, 0.85)
            if t:
                break
        if not t:
            log("⚠ Choice 상자를 눌렀는데 고르는 창이 안 떠요")
            return False
        self._enh_click(self._enh_at(t, T, (757, 406)), 1, 0.8)                # 맨 마지막 = 화룡의 수정 상자
        d = self._enh_find("강_직접입력.png", 0.8) or self._enh_at(t, T, (815, 531))
        self._enh_click(d, 1, 0.6)
        mx = self._enh_wait("강_숫자판MAX.png", 4, 0.8)
        if not mx:
            log("⚠ Choice: 숫자판이 안 떠요")
            self._enh_click(self._enh_at(t, T, (593, 596)), 1, 0.8)           # 취소
            return False
        ref = self.ENH_KEYS["MAX"]
        for _ in range(6):
            self._enh_click(self._enh_at(mx, ref, self.ENH_KEYS["del"]), 1, 0.08)
        for ch in "999":
            self._enh_click(self._enh_at(mx, ref, self.ENH_KEYS[ch]), 1, 0.12)
        self._enh_click(self._enh_at(mx, ref, self.ENH_KEYS["ok"]), 1, 0.8)
        a = self._enh_wait("강_모두확인.png", 4, 0.75)
        if not a:
            log("⚠ Choice: 모두 확인 버튼을 못 찾음")
            self._enh_click(self._enh_at(t, T, (593, 596)), 1, 0.8)
            return False
        log("▶ Choice 상자 → 화룡의 수정 상자 999개 → 모두 확인")
        self._enh_click(a, 1, 2.0)
        end = time.perf_counter() + 180      # 렉·연출 끝날 때까지: 창이 닫히거나, 창 + 모두 확인 다시 파란색
        while not self.stop_flag.is_set():
            if not self._enh_find("강_초이스제목.png", 0.85):
                break
            bb, gg, rr = self._enh_px(self._enh_at(t, T, (735, 606)))
            if bb > rr + 30 and bb > 55:
                break
            if time.perf_counter() > end:
                log("⚠ 3분이 지나도 Choice 상자 열기가 안 끝남 → 그래도 계속")
                break
            time.sleep(0.5)
        if self._enh_find("강_초이스제목.png", 0.85):
            self._enh_click(self._enh_at(t, T, (593, 596)), 1, 1.0)           # 취소 (창 닫기)
        return True

    def _enh_open_boxes(self, log):
        """상자 더블클릭 → 직접입력 → (300 − 지금 칸) 입력 → 확인 → 모두 확인 → 다 들어오면 취소.
        → True 성공 / 'stop' 멈춰야 함 / False 다시"""
        x = self._enh_inv_open(log)
        if not x:
            return False
        n = self._enh_count(x)
        if n is None:
            time.sleep(0.5)
            n = self._enh_count(x)
        if n is None:
            log("⚠ 소지품 칸 수(○○○/300)를 못 읽었어요 → 다시")
            return False
        free = 300 - n
        log(f"🎒 소지품 {n}/300 → 상자 {free}개 열기")
        if free <= 0:
            log("⛔ 소지품이 꽉 찼어요 (5강 화룡의 수정 정리 필요) → 멈춤")
            return "stop"
        b = self._enh_find("강_상자.png", 0.8, self.INV_GRID, x)
        if not b:      # 맨 위로 올려서 한 번 더
            self._hunt_front()
            self.ms.position = (int(x[0] - 340 * (self._enh_k or 1)), int(x[1] + 220 * (self._enh_k or 1)))
            for _ in range(6):
                self.ms.scroll(0, 3)
                time.sleep(0.15)
            time.sleep(0.6)
            b = self._enh_find("강_상자.png", 0.8, self.INV_GRID, x)
        if not b:      # 화룡의 수정 상자가 없으면 Choice 상자에서 999개 받아서 다시
            if not self._enh_choice_open(log, x):
                log("⛔ 소지품에 상자가 없어요 → 멈춤")
                return "stop"
            b = self._enh_find("강_상자.png", 0.8, self.INV_GRID, x)
        if not b:
            log("⛔ Choice 상자를 열었는데 화룡의 수정 상자가 안 보여요 → 멈춤")
            return "stop"
        self._enh_click(b, 1, 0.35)          # 더블클릭 (너무 빠르면 씹혀서 0.35초 간격)
        self._enh_click(b, 1, 0.3)
        t = self._enh_wait("강_보상제목.png", 5, 0.8)
        if not t:
            log("⚠ 상자를 눌렀는데 보상 창이 안 떠요 → 다시")
            return False
        d = self._enh_find("강_직접입력.png", 0.8)
        if not d:
            log("⚠ 직접입력 버튼을 못 찾음 → 다시")
            return False
        self._enh_click(d, 1, 0.5)
        mx = self._enh_wait("강_숫자판MAX.png", 4, 0.8)
        if not mx:
            log("⚠ 숫자판이 안 떠요 → 다시")
            return False
        ref = self.ENH_KEYS["MAX"]
        for _ in range(6):
            self._enh_click(self._enh_at(mx, ref, self.ENH_KEYS["del"]), 1, 0.08)
        for ch in str(free):
            self._enh_click(self._enh_at(mx, ref, self.ENH_KEYS[ch]), 1, 0.12)
        self._enh_click(self._enh_at(mx, ref, self.ENH_KEYS["ok"]), 1, 0.6)
        a = self._enh_wait("강_모두확인.png", 4, 0.75)
        if not a:
            log("⚠ 모두 확인 버튼을 못 찾음 → 다시")
            return False
        log(f"▶ {free} 입력 → 모두 확인")
        self._enh_click(a, 1, 2.0)
        end = time.perf_counter() + 180      # 렉 + 보상 연출 끝날 때까지: 보상 창 + 모두 확인 다시 파란색
        while not self.stop_flag.is_set():
            if self._enh_find("강_보상제목.png", 0.8):
                bb, gg, rr = self._enh_px(self._enh_at(a, (773, 596), (715, 606)))      # 버튼 왼쪽 바탕: 파랑 = 다시 눌러짐
                if bb > rr + 30 and bb > 55:
                    break
            if time.perf_counter() > end:
                log("⚠ 3분이 지나도 상자 열기가 안 끝남 → 그래도 계속")
                break
            time.sleep(0.5)
        self._enh_click(self._enh_at(a, (773, 596), (593, 596)), 1, 1.0)      # 취소
        return True

    def _enh_craft(self, log):
        """상자 꾹 → 제작 재료 → +3 화룡의 수정 → 수량(빈칸 수 넘지 않게 +50·+10) → 제작 → Skip → 확인 → X.
        → True 성공 / 'stop' 멈춰야 함 / False 다시"""
        x = self._enh_inv_open(log)
        if not x:
            return False
        self._enh_click(self._enh_at(x, self.INV_X, (933, 123)), 1, 0.8)        # 검색 초기화 (검색돼 있으면 칸 수가 검색된 개수로 나옴)
        n = self._enh_count(x)
        if n is None:
            time.sleep(0.5)
            n = self._enh_count(x)
        if n is None:
            log("⚠ 소지품 칸 수(○○○/300)를 못 읽었어요 → 다시")
            return False
        free = 300 - n
        if free < 1:      # 칸이 없으면 제작은 건너뛰고 있는 +3부터 강화
            log("🎒 소지품 300/300 → 제작 건너뛰고 강화부터")
            return True
        b = self._enh_find("강_상자.png", 0.8, self.INV_GRID, x)
        if not b:      # 소지품 맨 위로 올려서 다시 (검색은 안 씀: 검색하면 칸 수가 검색된 개수로 바뀜)
            log("↑ 상자가 안 보임 → 소지품 맨 위로 올림")
            self._hunt_front()
            self.ms.position = (int(x[0] - 340 * (self._enh_k or 1)), int(x[1] + 220 * (self._enh_k or 1)))
            time.sleep(0.2)
            for _ in range(15):
                self.ms.scroll(0, 1)
                time.sleep(0.08)
            time.sleep(0.8)
            b = self._enh_find("강_상자.png", 0.8, self.INV_GRID, x)
        if not b:      # 화룡의 수정 상자가 없으면 Choice 상자에서 999개 받아서 다시
            if not self._enh_choice_open(log, x):
                log("⛔ 소지품에 화룡의 수정 상자가 없어요 → 멈춤")
                return "stop"
            b = self._enh_find("강_상자.png", 0.8, self.INV_GRID, x)
        if not b:
            log("⛔ Choice 상자를 열었는데 화룡의 수정 상자가 안 보여요 → 멈춤")
            return "stop"
        for _ in range(2):
            self._enh_hold(b, 1.3)
            j = self._enh_wait("강_제작재료.png", 3, 0.8)
            if j:
                break
        else:
            log("⚠ 상자를 꾹 눌렀는데 '제작 재료'가 안 보여요 → 다시")
            return False
        self._enh_click(j, 1, 0.8)
        t = self._enh_wait("강_제작가능.png", 4, 0.8)
        if not t:
            log("⚠ 제작 가능 아이템 창이 안 떠요 → 다시")
            return False
        self._enh_click(self._enh_at(t, (693, 132), (530, 343)), 1, 1.5)       # +3 화룡의 수정
        m = self._enh_wait("강_제작제목.png", 6, 0.8)
        if not m:
            log("⚠ 제작 화면이 안 떠요 → 다시")
            return False
        f50 = (free - 1) // 50                 # 처음 1개 + 50씩 + 10씩 → 빈칸 수를 넘지 않게
        f10 = (free - 1 - f50 * 50) // 10
        q = 1 + f50 * 50 + f10 * 10
        ref = (1148, 46)
        if self._enh_mat_short(m):            # 1개 만들 상자도 모자람 (재료 '총합 6 / 9' 빨강)
            return self._enh_box_refill(log, m, "상자가 1개 만들 만큼도 없음")
        log(f"🎒 소지품 {n}/300 (빈칸 {free}) → +3 화룡의 수정 {q}개 제작 (+50×{f50}, +10×{f10})")
        for _ in range(f50):
            self._enh_click(self._enh_at(m, ref, (1065, 736)), 1, 0.25)
        for _ in range(f10):
            self._enh_click(self._enh_at(m, ref, (927, 736)), 1, 0.25)
        if self._enh_mat_short(m):            # 정한 수량만큼 상자가 모자람 → 상자 더 받고 다시
            return self._enh_box_refill(log, m, f"{q}개 만들 상자가 모자람")
        self._enh_click(self._enh_at(m, ref, (1240, 736)), 1, 1.5)             # 제작
        end = time.perf_counter() + 180
        skipped = False
        while not self.stop_flag.is_set() and time.perf_counter() < end:
            ok = self._enh_find("강_결과확인.png", 0.85)
            if ok:
                self._enh_click(ok, 1, 1.2)
                break
            if not skipped:
                sk = self._enh_find("강_Skip.png", 0.85)
                if sk:
                    self._enh_click(sk, 1, 1.0)
                    skipped = True
                    continue
            time.sleep(0.4)
        m2 = self._enh_wait("강_제작제목.png", 6, 0.8)
        if m2:
            self._enh_click(self._enh_at(m2, ref, (1340, 47)), 1, 1.0)        # 제작 창 X
        return True

    def _enh_mat_short(self, m):
        """제작 화면 재료 줄 '총합 6 (창고 0) / 9' 가 빨강 = 상자 모자람 (m = 제작 제목 자리)"""
        k = self._enh_k or 1.0
        p = self._enh_at(m, (1148, 46), (760, 450))
        try:
            with mss.mss() as sc:
                im = np.array(sc.grab({"left": p[0], "top": p[1], "width": int(145 * k), "height": int(22 * k)}))[:, :, :3]
            r = im.reshape(-1, 3).astype(int)
            red = (r[:, 2] > 170) & (r[:, 1] < 90) & (r[:, 0] < 90)
            return int(red.sum()) >= max(40, int(150 * k * k))
        except Exception:
            return False

    def _enh_box_refill(self, log, m, why):
        """상자 모자람 → 제작 창 닫기 → Choice 상자에서 화룡의 수정 상자 999개 → 다시 제작부터(False)"""
        log(f"📦 {why} → 제작 창 닫고 Choice 상자에서 화룡의 수정 상자 999개 받기")
        self._enh_click(self._enh_at(m, (1148, 46), (1340, 47)), 1, 1.0)      # 제작 창 X
        x = self._enh_inv_open(log)
        if not x:
            return False
        if not self._enh_choice_open(log, x):
            log("⛔ 상자가 모자라는데 Choice 상자도 없어요 → 멈춤")
            return "stop"
        return False          # 상자 받았으니 처음부터 다시 제작

    def _enh_craft_open(self, log, what="합치기"):
        """≡ → 제작 → 장비 → 4번째(악세서리) → 아래로 끌어서 '수정' 하위 목록까지 → 제작 창 제목 자리 (못 가면 None)"""
        self._enh_escape()
        c = self._hunt_client()
        if not c:
            return None
        k = self._enh_k or c[3] / float(ENH_REF_H)
        mm = self._enh_find("강_메뉴제작.png", 0.85)          # 이미 메뉴가 열려 있으면 그대로
        for i in range(3):
            if mm or self.stop_flag.is_set():
                break
            mb = self._enh_find("강_메뉴.png", 0.8)
            if not mb:
                # ≡ 이 안 보임 = 다른 창(강화 결과·정보창 등)이 덮고 있음 → ESC로 닫고 다시 봄
                self._hunt_front()
                self._tap(keyboard.Key.esc)
                self._wait(1.0)
                self._enh_escape()
                mm = self._enh_find("강_메뉴제작.png", 0.85)
                if mm:
                    break
                mb = self._enh_find("강_메뉴.png", 0.8) or (int(c[0] + 1343 * k), int(c[1] + 39 * k))
            self._enh_click(mb, 1, 1.0)
            mm = self._enh_wait("강_메뉴제작.png", 4, 0.85)
        if not mm:
            log(f"⚠ {what}: 메뉴에서 '제작'이 안 보여요 (3번 시도) → 화면을 '강화_합치기_메뉴못찾음.png'로 저장")
            try:
                s = self._enh_shot()
                if s:
                    cv2.imencode(".png", s[0])[1].tofile(os.path.join(BASE_DIR, "강화_합치기_메뉴못찾음.png"))
            except Exception:
                pass
            self._hunt_front()
            self._tap(keyboard.Key.esc)
            return None
        self._enh_click(mm, 1, 2.0)
        t = self._enh_wait("강_제작제목.png", 6, 0.8)
        if not t:
            log(f"⚠ {what}: 제작 창이 안 떠요")
            return None
        ref = (1148, 46)
        self._enh_click(self._enh_find("강_제작장비탭.png", 0.85) or self._enh_at(t, ref, (282, 113)), 1, 1.3)
        if not self._enh_find("강_화룡헤더.png", 0.85):
            self._enh_click(self._enh_at(t, ref, (150, 423)), 1, 1.2)      # 왼쪽 4번째(악세서리) → 오른쪽에 하위 목록
            a, b = self._enh_at(t, ref, (397, 640)), self._enh_at(t, ref, (397, 250))
            self._hunt_front()
            self.ms.position = a                                            # 하위 목록은 휠이 안 먹음 → 눌러서 위로 끌기
            time.sleep(0.15)
            self.ms.press(mouse.Button.left)
            for i in range(1, 9):
                self.ms.position = (a[0], int(a[1] + (b[1] - a[1]) * i / 8))
                time.sleep(0.05)
            time.sleep(0.25)
            self.ms.release(mouse.Button.left)
            time.sleep(0.8)
            q = self._enh_find("강_하위수정.png", 0.85, (-870, 100, -620, 640), t)
            if not q:
                log(f"⚠ {what}: 하위 목록에서 '수정'을 못 찾음")
                self._enh_click(self._enh_at(t, ref, (1340, 47)), 1, 1.0)
                return None
            self._enh_click(q, 1, 1.3)
        return t

    def _enh_merge(self, log):
        """+5 합치기: ≡ → 제작 → 장비 → 4번째(악세서리) → 아래로 끌어서 '수정' → +5 축복받은 화룡의 수정 → ▼(최대) → 제작 → Skip → 확인 → X
        (+5 화룡의 수정 2개 → +5 축복받은 1개. +5가 2개 안 되면 목록에 없거나 제작이 안 됨 → 그냥 닫음)"""
        t = self._enh_craft_open(log, "합치기")
        if not t:
            return False
        ref = (1148, 46)
        k = self._enh_k or 1.0
        p5 = self._enh_find("강_플5축복.png", 0.95, (-778, 140, -460, 630), t)
        if not p5:
            log("ℹ 합치기: '+5 축복받은 화룡의 수정'이 목록에 없음 (+5가 모자람) → 건너뜀")
            self._enh_click(self._enh_at(t, ref, (1340, 47)), 1, 1.0)
            return False
        self._enh_click((p5[0] + int(80 * k), p5[1]), 1, 1.2)
        self._enh_click(self._enh_find("강_최대화살표.png", 0.8) or self._enh_at(t, ref, (1208, 279)), 1, 0.8)
        log("▶ 합치기: +5 화룡의 수정 2개 → +5 축복받은 (▼ 최대 수량) 제작")
        self._enh_click(self._enh_at(t, ref, (1240, 736)), 1, 1.5)             # 제작
        end = time.perf_counter() + 120
        skipped = False
        while not self.stop_flag.is_set() and time.perf_counter() < end:
            ok = self._enh_find("강_결과확인.png", 0.85)
            if ok:
                self._enh_click(ok, 1, 1.2)
                break
            if not skipped:
                sk = self._enh_find("강_Skip.png", 0.85)
                if sk:
                    self._enh_click(sk, 1, 1.0)
                    skipped = True
                    continue
            if not skipped and time.perf_counter() > end - 112:
                break        # 8초 지나도 결과 창이 없으면 (+5가 모자라 제작 안 됨) 그냥 닫음
            time.sleep(0.4)
        t2 = self._enh_wait("강_제작제목.png", 5, 0.8)
        if t2:
            self._enh_click(self._enh_at(t2, ref, (1340, 47)), 1, 1.0)
        return True

    def _enh_bless3(self, log):
        """+3 축복받은 만들기: ≡ → 제작 → 장비 → 악세서리 → 아래로 끌어서 '수정' → +3 축복받은 화룡의 수정 → ▼(최대) → 제작 → Skip → 확인 → X
        (+3 화룡의 수정 → +3 축복받은. 목록 순서는 +5 축복받은 / +3 축복받은 / +3 화룡의 수정)"""
        t = self._enh_craft_open(log, "+3 축복")
        if not t:
            return False
        ref = (1148, 46)
        k = self._enh_k or 1.0
        p5 = None
        f5 = self._enh_find("강_플5축복.png", 0.95, (-778, 140, -460, 630), t)
        if f5:
            # '+5 축복받은' 바로 아랫줄(70)이 '+3 축복받은' — 그 줄 근처에서만 찾음 (+5 줄과 글자가 거의 같아서)
            dx, dy = (f5[0] - t[0]) / k, (f5[1] - t[1]) / k
            p5 = self._enh_find("강_플3축복.png", 0.85, (dx - 40, dy + 40, dx + 200, dy + 100), t)
        if not p5:
            p5 = self._enh_find("강_플3축복.png", 0.97, (-778, 140, -300, 630), t)
        if not p5:
            log("ℹ +3 축복: '+3 축복받은 화룡의 수정'이 목록에 없음 → 건너뜀")
            self._enh_click(self._enh_at(t, ref, (1340, 47)), 1, 1.0)
            return False
        p5 = (p5[0] - int(39 * k), p5[1])      # 글자 왼쪽 끝 기준으로 맞춤 (+5 줄과 같은 자리 계산)
        self._enh_click((p5[0] + int(80 * k), p5[1]), 1, 1.2)
        self._enh_click(self._enh_find("강_최대화살표.png", 0.8) or self._enh_at(t, ref, (1208, 279)), 1, 0.8)
        log("▶ +3 축복: +3 화룡의 수정 → +3 축복받은 (▼ 최대 수량) 제작")
        self._enh_click(self._enh_at(t, ref, (1240, 736)), 1, 1.5)             # 제작
        end = time.perf_counter() + 120
        skipped = False
        while not self.stop_flag.is_set() and time.perf_counter() < end:
            ok = self._enh_find("강_결과확인.png", 0.85)
            if ok:
                self._enh_click(ok, 1, 1.2)
                break
            if not skipped:
                sk = self._enh_find("강_Skip.png", 0.85)
                if sk:
                    self._enh_click(sk, 1, 1.0)
                    skipped = True
                    continue
            if not skipped and time.perf_counter() > end - 112:
                break        # 8초 지나도 결과 창이 없으면 (+5가 모자라 제작 안 됨) 그냥 닫음
            time.sleep(0.4)
        t2 = self._enh_wait("강_제작제목.png", 5, 0.8)
        if t2:
            self._enh_click(self._enh_at(t2, ref, (1340, 47)), 1, 1.0)
        return True

    def _enh_go_multi(self, log):
        """화룡의 수정 꾹 → 강화 → 다중 강화 탭 → 강화 단계 선택 자리"""
        x = self._enh_inv_open(log)
        if not x:
            return None
        g = self._enh_find("강_수정.png", 0.85, self.INV_GRID, x)
        if not g:
            log("⚠ 소지품에서 화룡의 수정을 못 찾음")
            return None
        for _ in range(2):
            self._enh_hold(g, 1.3)
            e = self._enh_wait("강_정보강화.png", 3, 0.8)
            if e:
                break
        else:
            log("⚠ 화룡의 수정을 꾹 눌렀는데 강화 버튼이 안 보여요")
            return None
        self._enh_click(e, 1, 1.2)
        s = None
        for i in range(5):      # 다중 강화 탭: 눌렀는데 안 바뀌면(창 뜨는 중에 눌러서 씹힘) 다시 누름
            m = self._enh_wait("강_다중탭.png", 5, 0.75)
            if not m:
                break
            self._wait(0.5)
            self._enh_click(m, 1, 0.3)
            s = self._enh_wait("강_단계선택.png", 2.5, 0.8)
            if s:
                break
            # 왼쪽은 다중 강화로 바뀌었는데 오른쪽이 '주문서'에 머물러 있으면 → 오른쪽 '장비' 탭 누름
            self._enh_click(self._enh_at(m, (826, 125), (1065, 125)), 1, 0.3)
            s = self._enh_wait("강_단계선택.png", 2.5, 0.8)
            if s:
                break
            log(f"↺ 다중 강화 화면(장비 목록)이 안 뜸 → 다시 ({i + 1})")
        if not s:
            log("⚠ 다중 강화 화면(강화 단계 선택)이 안 보여요")
        return s

    def _enh_list_has(self, s):
        """다중 강화 왼쪽 목록에 화룡의 수정이 있는지 (s = 강화 단계 선택 자리)"""
        return bool(self._enh_find("강_수정.png", 0.8, (-624, -312, -124, -142), s, scale=0.8))   # 목록 칸은 소지품보다 작음

    # 일괄 선택 창 체크칸 자리 (기준 화면, 창 제목 '일괄 선택' = (1035, 126)): 0·+2·+4·+6·+8 왼쪽 / +1·+3·+5·+7·+9 오른쪽
    @staticmethod
    def _enh_lv_box(lv):
        return (1015 if lv % 2 == 0 else 1215, 260 + 67 * (lv // 2))

    def _enh_one_batch(self, log, s, lv=3, to=5):
        """+lv 만 체크 → 확인 → +to → 강화 시작 → 확인 → 끝날 때까지. (기본: +3 → +5)
        → True 한 번 강화함 / 'empty' 강화할 게 없음 / 'stop' 주문서 없음 / False 다시"""
        self._enh_click(s, 1, 0.8)
        b = self._enh_wait("강_일괄선택.png", 4, 0.8)
        if not b:
            log("⚠ 일괄 선택 창이 안 떠요")
            return False
        # 원하는 단계(+lv)만 체크: 체크칸은 누를 때마다 켜짐/꺼짐 → 주황 체크를 보고 다를 때만 누름
        # (+5→+6 강화 뒤엔 +5가 체크된 채로 남아 있을 수 있어서, 다른 단계 체크는 풀어 둠)
        if self._enh_checked(b, (1015, 193)):                                     # '전체' 체크돼 있으면 풀기
            self._enh_click(self._enh_at(b, (1035, 126), (1015, 193)), 1, 0.5)
        for L in range(10):
            want = (L == lv)
            pt = self._enh_lv_box(L)
            for _ in range(3):
                if self._enh_checked(b, pt) == want:
                    break
                self._enh_click(self._enh_at(b, (1035, 126), pt), 1, 0.4)
        self._enh_click(self._enh_at(b, (1035, 126), (1165, 607)), 1, 1.0)       # 확인
        tpl, thr, ref_pt = {5: ("강_플5.png", 0.95, (672, 487)), 6: ("강_플6.png", 0.97, (721, 487))}[to]
        p5 = self._enh_find(tpl, thr, (-630, -145, -120, -95), s)                  # 목표 단계 (단계 줄이 바뀌어도 글자로 찾음)
        self._enh_click(p5 or self._enh_at(s, (1074, 607), ref_pt), 1, 0.6)
        st = self._enh_at(s, (1074, 607), (697, 606))                            # 강화 시작
        lit = False
        for _ in range(8):       # 버튼 바탕 빨강 = 켜짐 (켜지는 데 조금 걸릴 수 있어 2초까지 봄, 여러 점 중 하나라도)
            for px in ((612, 600), (630, 612), (770, 600), (790, 612)):
                bb, gg, rr = self._enh_px(self._enh_at(s, (1074, 607), px))
                if rr > 100 and rr > gg + 50:
                    lit = True
            if lit:
                break
            time.sleep(0.25)
        if not lit:      # +lv 가 없음(다 강화함) 또는 주문서 없음 → 다시 제작해 보고, 제작 직후에도 그러면 멈춤
            return "empty"
        log(f"▶ +{lv} 전부 → +{to} 강화 시작")
        self._enh_click(st, 1, 0.8)
        c = self._enh_wait("강_진행확인.png", 5, 0.75)
        if c:
            self._enh_click(self._enh_at(c, (695, 516), (815, 641)), 1, 1.5)     # 확인
        end = time.perf_counter() + 1200
        gray = 0
        while not self.stop_flag.is_set() and time.perf_counter() < end:
            c = self._enh_find("강_진행확인.png", 0.75)
            if c:
                self._enh_click(self._enh_at(c, (695, 516), (815, 641)), 1, 1.0)
                continue
            # 강화 중엔 아래 버튼 글자가 '취소' → 끝나면 다시 '강화 시작' (5강 된 건 목록에 남아서 목록으로는 못 봄)
            done = bool(self._enh_find("강_강화시작.png", 0.85, (-460, -40, -290, 40), s))
            gray = gray + 1 if done else 0
            if gray >= 3:
                log("✅ 강화 끝")
                return True
            time.sleep(1.0)
        return True

    def _enh_checked(self, b, pt=(1215, 327)):
        """일괄 선택 체크칸(기준 화면 자리 pt, 기본 +3)에 주황 체크 표시가 있는지"""
        k = self._enh_k or 1.0
        p = self._enh_at(b, (1035, 126), (pt[0] - 15, pt[1] - 15))
        with mss.mss() as sc:
            im = np.array(sc.grab({"left": p[0], "top": p[1], "width": max(4, int(30 * k)), "height": max(4, int(30 * k))}))
        r = im[:, :, :3].reshape(-1, 3).astype(int)
        m = (r[:, 2] > 180) & (r[:, 1] > 90) & (r[:, 0] < 90) & (r[:, 2] - r[:, 0] > 110)
        return int(m.sum()) >= 30

    def _enh_scrolls(self, s):
        """다중 강화 창(단계 선택 자리 s)에서 주문서 개수 읽기 → 숫자 또는 None"""
        k = self._enh_k or 1.0
        p = self._enh_at(s, (1074, 607), (655, 250))
        try:
            with mss.mss() as sc:
                im = np.array(sc.grab({"left": p[0], "top": p[1], "width": int(90 * k), "height": int(28 * k)}))[:, :, :3]
            if abs(k - 1.0) > 0.02:
                im = cv2.resize(im, (90, 28), interpolation=cv2.INTER_AREA)
            return enh_read_number(im)
        except Exception:
            return None

    def _enh_six(self, log):
        """+5 → +6 다중 강화 한 번 → 'stop' / True / False / 'empty'"""
        s = self._enh_go_multi(log)
        if not s:
            self._enh_escape()
            return False
        r6 = self._enh_one_batch(log, s, 5, 6)
        if r6 == "empty":
            log("ℹ 강화할 +5가 없음 → +6 강화는 쉬고 평소대로 (+5가 새로 생기면 다시)")
            self._enh_no5 = True
        self._enh_escape()
        return r6

    def _enh_scroll_round(self, log):
        """주문서 모으기 한 바퀴: 상자 열기(빈칸만큼) → 0 → +5 → 주문서 개수 읽기.
        주문서 5000장 이상이면 모으기 끝 → 다시 +3 축복 만들기. → 'stop' / True / False"""
        x = self._enh_inv_open(log)
        if not x:
            return False
        self._enh_click(self._enh_at(x, self.INV_X, (933, 123)), 1, 0.8)        # 검색 초기화
        self._enh_escape()
        rb = self._enh_open_boxes(log)
        if rb == "stop" or not rb:
            return rb
        self._enh_escape()
        s0 = self._enh_go_multi(log)
        if not s0:
            self._enh_escape()
            return False
        r0 = self._enh_one_batch(log, s0, 0, 5)
        if r0 == "stop":
            return "stop"
        if r0 is True:
            self._enh_no5 = False
        sc = self._enh_scrolls(self._enh_find("강_단계선택.png", 0.8) or s0)
        self._enh_escape()
        if sc is None:
            log("📜 주문서 개수를 못 읽음 → 모으기 계속")
        elif sc >= 5000:
            log(f"📜 주문서 {sc:,}장 (5000 넘음) → 모으기 끝, 다시 +3 축복 만들기로")
            self._enh_scroll_mode = False
        else:
            log(f"📜 주문서 {sc:,}장 → 5000장까지 상자 열기·0→+5 계속")
        if r0 == "empty" and not (sc and sc > 0):
            log("⛔ 0 → +5 강화도 안 켜짐 (주문서 0장?) → 멈춤")
            return "stop"
        return True

    def _enh_run(self):
        log = self._srv_log
        try:
            if not self._enh_setup():
                log("⚠ '악몽' 게임 창을 못 찾았어요 (본케 창을 켜 두고 다시)")
                return
            log("⚒ 강화 매크로 시작: 상자로 +3 화룡의 수정 제작(빈칸만큼) → 제작에서 +3 축복받은 으로 → +3→+5 다중 강화 → 반복 (F8 정지)")
            fails = 0
            self._enh_empty_n = 0
            self._enh_no5 = False
            self._enh_box_tried = False
            self._enh_scroll_mode = False
            while not self.stop_flag.is_set():
                if fails >= 6:
                    log("⛔ 6번 연속 진행 못 함 → 멈춤 (화면 확인 필요)")
                    return
                if getattr(self, "_enh_scroll_mode", False):      # 주문서 모으는 중 (5000장까지)
                    rs = self._enh_scroll_round(log)
                    if rs == "stop":
                        return
                    fails = 0 if rs else fails + 1
                    continue
                r = self._enh_craft(log)
                if r == "stop":
                    return
                if not r:
                    fails += 1
                    self._enh_escape()
                    continue
                self._enh_bless3(log)          # 만든 +3 화룡의 수정 → 제작에서 +3 축복받은 으로 바꾼 뒤 강화
                s = self._enh_go_multi(log)
                if not s:
                    fails += 1
                    self._enh_escape()
                    continue
                fails = 0
                did = False
                while not self.stop_flag.is_set():
                    r = self._enh_one_batch(log, s)
                    if r == "stop":
                        return
                    if r == "empty":
                        if not did and not getattr(self, "_enh_box_tried", False):
                            # 만들었는데 강화가 안 켜짐 = 주문서가 없음 → 주문서 모으기: 상자 열기(빈칸만큼) → 0 → +5 를 5000장까지
                            self._enh_box_tried = True
                            self._enh_scroll_mode = True
                            self._enh_empty_n = 0
                            log("📜 강화 시작이 안 켜짐 → 주문서가 없는 걸로 보고 모으기 시작: 상자 열기(빈칸만큼) → 0 → +5, 5000장 될 때까지")
                            break
                        if not did:
                            empty_after_craft = getattr(self, "_enh_empty_n", 0) + 1
                            self._enh_empty_n = empty_after_craft
                            if empty_after_craft >= 2:
                                log("⛔ 강화할 +3이 없고 더 만들지도 못함 (주문서·상자·소지품 칸 확인) → 멈춤")
                                return
                        log("↺ +3 없음 → 창 닫고 다시 제작")
                        break
                    did = True
                    self._enh_empty_n = 0
                    self._enh_no5 = False          # (지금은 +6 강화를 안 씀 — 남겨 둔 값)
                    self._enh_box_tried = False    # 강화가 됐으니 다음에 주문서가 떨어지면 다시 상자 열기
                    if not r:
                        fails += 1
                        break
                    s = self._enh_find("강_단계선택.png", 0.8) or s
                self._enh_escape()
        except Exception as e:
            log(f"⚠ 강화 매크로 오류: {e}"[:200])
        finally:
            self.running = False
            self._hunting = False
            self.ui(lambda: self.set_status("정지됨", "#dfe6e9"))

    def _enh_escape(self):
        """열려 있는 창(강화창·소지품·정보창) X 눌러 다 닫기"""
        for _ in range(4):
            if self.stop_flag.is_set():
                return
            x = self._enh_find("강_소지품X.png", 0.8)
            if not x:
                return
            self._enh_click(x, 1, 0.8)

    def _ask_enh_box(self):
        """기준 상자 지정: 소지품 연 상태에서 3초 안에 상자 위에 마우스 → 그 그림 저장(강화상자.png, 이 PC에만)"""
        if not self._enh_setup():
            messagebox.showinfo("강화 상자", "'악몽' 게임 창을 못 찾았어요.", parent=self.root)
            return
        if not messagebox.askokcancel("강화 상자", "본케 창에서 소지품을 열어 두고 [확인]을 누른 뒤\n"
                                      "3초 안에 기준 상자 위에 마우스를 올려 두세요.", parent=self.root):
            return
        self.root.after(3000, self._enh_box_grab)

    def _enh_box_grab(self):
        try:
            x, y = self.ms.position
            s = self._enh_shot()
            k = self._enh_k
            if not k:
                if self._enh_find("강_소지품X.png", 0.75, shot=s):
                    k = self._enh_k
            k = k or s[1].shape[0] / float(ENH_REF_H)
            im, g, ox, oy = s
            cx, cy = x - ox, y - oy
            crop = im[int(cy - 33 * k):int(cy + 13 * k), int(cx - 32 * k):int(cx + 32 * k)]
            crop = cv2.resize(crop, (64, 46), interpolation=cv2.INTER_AREA)
            cv2.imencode(".png", crop)[1].tofile(os.path.join(BASE_DIR, "강화상자.png"))
            _ENH_TPL.pop("강_상자.png", None)
            messagebox.showinfo("강화 상자", "기준 상자를 저장했어요. [⚒ 강화]를 누르면 시작합니다.", parent=self.root)
        except Exception as e:
            messagebox.showerror("강화 상자", f"저장 실패: {e}", parent=self.root)

    # ===================== 부활 복귀: 죽음 → 재시작 → 경험치 복구 → 중앙 광장 → AUTO (판단은 부활복귀.py) =====================
    REVIVE_NAME = "Hcsnefs"          # 이 캐릭터 창만 지킴 (창 제목이 다 '리니지M'이라 화면 속 얼굴·이름으로 찾음)

    def _revive_windows(self):
        """화면에 떠 있는 리니지M 게임 창들 (본캐 '악몽' 창은 뺌)"""
        out = []
        for h in self._list_lineage_hwnds():
            try:
                if ctypes.windll.user32.IsWindowVisible(h) and "악몽" not in self._win_title(h):
                    out.append(h)
            except Exception:
                pass
        return sorted(out)

    def start_revive(self):
        if self.running:
            self.set_status("다른 작업이 돌고 있어요 → 정지(F8) 후 다시", "#ff7675")
            return
        if getattr(self, "_pc_mode", "데스크탑용") == "노트북용":
            messagebox.showinfo("부활 복귀", "부활 복귀는 PC에서만 돌립니다.", parent=self.root)
            return
        self.stop_flag.clear()
        self.running = True
        self._hunting = self._reviving = True     # _hunting: 업데이트·서버 감시가 게임 창을 끄지 않게
        self.set_status(f"💀 부활 복귀: {self.REVIVE_NAME} 창 찾는 중 (F8 정지)", "#55efc4")
        threading.Thread(target=self._revive_run, daemon=True).start()

    def _revive_run(self):
        log = self._srv_log
        try:
            from 부활복귀 import Eye, Revive
            u = ctypes.windll.user32
            app = self
            sf = os.path.join(BASE_DIR, "충전석시각.txt")
            try:
                stone = float(open(sf).read().strip())
            except Exception:
                stone = 0.0
            app._last_login_hwnd = None
            eye = Eye(IMG_DIR)
            area = {}                                 # 창 크기별 게임 화면 자리 (제목줄·옆 아이콘 줄 뺀 곳)
            POINTS = ((510, 80), (510, 453), (945, 198), (840, 444), (95, 92), (30, 25))
            last = {"st": "", "front": 0, "key": 0}

            def raise_win():
                """창을 맨 위로 (항상 위로 고정하지는 않음)"""
                h = app._last_login_hwnd
                if u.IsIconic(h):
                    u.ShowWindow(h, 9)
                for z in (-1, -2):
                    u.SetWindowPos(ctypes.c_void_p(h), ctypes.c_void_p(z), 0, 0, 0, 0, 0x0013)
                u.SetForegroundWindow(h)
                time.sleep(0.25)

            def at(p):
                c = app._hunt_client()
                if not c or c[2] < 300:
                    return None
                g = area.get(c[2:]) or (0, 0, c[2], c[3])
                k = g[2] / 1020.0
                return int(c[0] + g[0] + p[0] * k), int(c[1] + g[1] + p[1] * k)

            def grab(sc):
                """게임 화면만 찍기. 처음 보는 창 크기면 게임 화면 자리부터 찾음 (못 찾으면 None)"""
                c = app._hunt_client()
                if not c or c[2] < 300:
                    return None
                im = np.array(sc.grab({"left": c[0], "top": c[1], "width": c[2], "height": c[3]}))[..., :3].copy()
                if c[2:] not in area:
                    g = eye.locate(im)
                    if not g:
                        return None
                    area[c[2:]] = g
                x, y, w, h = area[c[2:]]
                return im[y:y + h, x:x + w].copy()

            def search(sc, pull):
                """떠 있는 리니지M 창 중 Hcsnefs 창 찾기. pull: 가려진 창도 하나씩 앞으로 꺼내 봄"""
                best = (0, None)
                for h in app._revive_windows():
                    if app.stop_flag.is_set():
                        return None
                    app._last_login_hwnd = h
                    if u.IsIconic(h) or not all(mine(at(p)) for p in POINTS):
                        if not pull:
                            continue
                        raise_win()
                        time.sleep(0.4)
                    im = grab(sc)
                    if im is None:
                        continue
                    name, face = eye.who(Eye.norm(im))
                    v = face + (1 if name >= 0.8 else 0)
                    if (face >= 0.8 or name >= 0.85) and v > best[0]:
                        best = (v, h)
                app._last_login_hwnd = None
                return best[1]

            def mine(q):
                h, r = app._last_login_hwnd, app._root_at(*q) if q else None
                return bool(r) and (r == h or u.GetAncestor(r, 3) == h)      # 3: 게임 창에 딸린 창이면 같은 창으로 봄

            class IO:
                def click(self, p):
                    if app.stop_flag.is_set():
                        return False
                    q = at(p)
                    if not mine(q):
                        raise_win()
                        q = at(p)
                        if not mine(q):              # 다른 창에 가려짐 → 엉뚱한 창을 누르지 않음
                            return False
                    app._click(q[0], q[1], 1)
                    return True

                def scroll(self, p, n):
                    q = at(p)
                    if mine(q):
                        app.ms.position = q
                        time.sleep(0.1)
                        app.ms.scroll(0, n)

                def key5(self):
                    if time.time() - last["key"] < 20:
                        return False
                    last["key"] = time.time()
                    if u.GetForegroundWindow() != app._last_login_hwnd:
                        raise_win()
                        if u.GetForegroundWindow() != app._last_login_hwnd:
                            return False             # 게임 창이 앞이 아님 → 다른 곳에 5가 찍히지 않게 20초 뒤 다시
                    app._tap(keyboard.KeyCode.from_vk(0x35))
                    return True

                def log(self, m):
                    log(m)

                def status(self, m):
                    if m != last["st"]:
                        last["st"] = m
                        app.ui(lambda: app.set_status(m, "#55efc4"))

                def shot(self, name):
                    try:
                        d = os.path.join(BASE_DIR, "막힘기록")
                        os.makedirs(d, exist_ok=True)
                        old = sorted(f for f in os.listdir(d) if f.startswith("부활_"))
                        for f in old[:-49]:
                            os.remove(os.path.join(d, f))
                        imwrite(os.path.join(d, time.strftime("부활_%m%d_%H%M%S_") + name + ".png"), last["img"])
                    except Exception:
                        pass

            def save_stone(t):
                with open(sf, "w") as f:
                    f.write(str(t))

            io = IO()
            rv = Revive(eye, io, stone_last=stone, stone_save=save_stone)
            log(f"💀 부활 복귀 시작: {self.REVIVE_NAME} 캐릭터만 (F8 누를 때까지)")
            gone = False
            covered = None
            pull_t = time.time() + 5                   # 5초 안에 못 찾으면 가려진 창도 꺼내 봄 (그 뒤로는 2분마다)
            with mss.mss() as sc:
                while not self.stop_flag.is_set():
                    if not self._hunt_alive():
                        pull = time.time() >= pull_t
                        if pull:
                            pull_t = time.time() + 120
                        h = search(sc, pull)
                        if h:
                            self._last_login_hwnd = h
                            gone = False
                            log(f"🎯 {self.REVIVE_NAME} 창 찾음 → 이 창만 지켜봄")
                        else:
                            if pull and not gone:
                                gone = True
                                log(f"🔌 {self.REVIVE_NAME} 창을 못 찾음 → 나타날 때까지 기다림 (로그인은 직접, 다른 캐릭터 창은 안 누름)")
                            io.status(f"🔍 {self.REVIVE_NAME} 창 찾는 중 (F8 정지)")
                            if not self._wait(3):
                                break
                            continue
                    if u.IsIconic(self._last_login_hwnd):
                        raise_win()
                    # 봐야 할 자리(사망 창·지명·AUTO)가 다른 창에 가려져 있으면 20초 뒤 앞으로 꺼냄
                    if not all(mine(at(p)) for p in POINTS):
                        covered = covered or time.time()
                        io.status("게임 창이 가려짐 → 잠시 뒤 앞으로 꺼냄")
                        if time.time() - covered >= 20:
                            covered = time.time()
                            raise_win()
                            bad = [app._root_at(*at(p)) for p in POINTS if not mine(at(p))]
                            if bad and not last.get("cov"):
                                last["cov"] = 1
                                log(f"⚠ 게임 창이 계속 가려져 있음: '{app._win_title(bad[0]) or '제목 없는 창'}' (사냥 화면이 보여야 죽은 걸 알 수 있음)")
                        if not self._wait(1):
                            break
                        continue
                    covered = None
                    img = grab(sc)
                    if img is None:
                        io.status("게임 화면 자리를 찾는 중")
                    else:
                        last["img"] = img
                        if rv.tick(img) == "alien":
                            log(f"⚠ 이 창의 캐릭터가 {self.REVIVE_NAME}가 아님 → 손 떼고 다시 찾음")
                            self._last_login_hwnd = None
                            pull_t = time.time() + 120
                    if not self._wait(0.8):
                        break
            log(f"■ 부활 복귀 멈춤 (죽음 {rv.death_total}번, 복구에 쓴 다이아 {rv.dia}개)")
        except Exception as e:
            log(f"⚠ 부활 복귀 오류: {e}"[:300])
            msg = f"부활 복귀 오류: {e}"[:300]
            self.ui(lambda: messagebox.showerror("부활 복귀", msg, parent=self.root))
        finally:
            self._last_login_hwnd = None
            self.running = False
            self._hunting = self._reviving = False
            self.ui(lambda: self.set_status("정지됨", "#dfe6e9"))

    def _ask_recv_account(self):
        """받는계정.txt 적기 (통장 계정 아이디·비번)"""
        from tkinter import simpledialog
        cur = self._recv_account() or {}
        i = simpledialog.askstring("통장 계정", "이 PC의 거래 받는 캐릭터(통장) 계정 아이디:",
                                   initialvalue=cur.get("id", ""), parent=self.root)
        if not i:
            return
        pw = simpledialog.askstring("통장 계정", f"{i.strip()} 비밀번호:", show="*", parent=self.root)
        if not pw:
            return
        with open(os.path.join(BASE_DIR, "받는계정.txt"), "w", encoding="utf-8") as f:
            f.write("# 거래 받는 캐릭터(통장) 계정 — 이 PC에만 있음\n" + f"{i.strip()} {pw.strip()}\n")
        messagebox.showinfo("통장 계정", f"저장했습니다: {i.strip()}\n서버 리부트 등으로 통장 창이 꺼지면 자동으로 로그인합니다.",
                            parent=self.root)

    def _recover_server(self, resume=False):
        """서버 끊김 → 창 다 끄기 → 서버 온라인 될 때까지 기다리기 → 받는 캐릭터 켜기 → 시나리오2부터 다시"""
        self._recovering = True
        self.running = True
        ok_restart = False
        try:
            self.stop_flag.clear()
            self.ui(lambda: self.set_status("🔌 서버 끊김 → 복구 중 (F8 정지)", "#ffeaa7"))
            try:
                with open(os.path.join(BASE_DIR, "복구중.txt"), "w", encoding="utf-8") as f:
                    f.write(str(int(time.time())))
            except Exception:
                pass
            pos = None
            rects = [] if resume else self._b_window_rects()
            if rects:
                # 받는 캐릭터 창 자리 기억 (여러 개면 가장 큰 창)
                rr = max(rects, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
                pos = (rr[0], rr[1])
                try:
                    with open(os.path.join(BASE_DIR, "받는창위치.txt"), "w", encoding="utf-8") as f:
                        f.write(f"{pos[0]},{pos[1]}")
                except Exception:
                    pass
            else:
                try:
                    pos = tuple(int(v) for v in open(os.path.join(BASE_DIR, "받는창위치.txt"),
                                                     encoding="utf-8").read().strip().split(","))[:2]
                except Exception:
                    pos = None
            if not resume:
                self._close_all_lineage()
            self._srv_log("⏳ 서버 온라인 될 때까지 30초마다 접속기 ↻ 눌러 확인")
            t0 = time.time()
            last_note = t0
            while not self.stop_flag.is_set():
                st = self._server_online(True)
                if st:
                    break
                if time.time() - last_note >= 300:
                    last_note = time.time()
                    self._srv_log(f"⏳ 아직 서버 온라인 아님 ({int((time.time() - t0) // 60)}분째)"
                                  + (" · 접속기를 못 찾음" if st is None else ""))
                left = int(time.time() - t0)
                self.ui(lambda l=left: self.set_status(f"🔌 서버 기다리는 중 ({l // 60}분 {l % 60}초, F8 정지)", "#ffeaa7"))
                if not self._wait(30):
                    break
            if self.stop_flag.is_set():
                return
            _w = max(60, 180 - int(time.time() - t0))     # 끊긴 뒤 최소 3분은 기다림 (서버가 막 켜진 직후 로그인 실패 방지)
            self._srv_log(f"✅ 서버 온라인 ({int((time.time() - t0) // 60)}분 기다림) → {_w}초 뒤 받는 캐릭터 켜기")
            if not self._wait(_w):
                return
            acc = self._recv_account()
            if self._list_lineage_hwnds():
                self._srv_log("받는 캐릭터 창이 이미 켜져 있음 (손으로 켬) → 접속은 건너뜀")
                acc = "skip"
            cfg = getattr(self, "_last_cfg", None) or {"game_keys": False, "step_gap": 0.5, "name_len": 8}
            if acc == "skip":
                pass
            elif not acc:
                self._srv_log("⚠ 받는계정.txt 가 없음 → 받는 캐릭터는 직접 켜 주세요 (2분 뒤 시나리오 시작)")
                if not self._wait(120):
                    return
            else:
                done = False
                for _try in range(8):
                    if self._recv_login(acc, cfg, pos):
                        done = True
                        break
                    self._close_new_client()
                    self._dismiss_error_popups()
                    self._srv_log(f"받는 캐릭터 켜기 {_try + 1}번째 실패 → 1분 뒤 다시")
                    if not self._wait(60):
                        return
                self._srv_log("✅ 받는 캐릭터 켬" if done else "⚠ 받는 캐릭터를 8번 켜 봤지만 실패 → 그래도 시나리오 시작")
                if not self._wait(5):
                    return
            ok_restart = True
        except Exception as e:
            self._srv_log(f"⚠ 서버 복구 중 오류: {e}"[:200])
            ok_restart = not self.stop_flag.is_set()
        finally:
            self._recovering = False
            self._srv_flag = False
            self.running = False
            if ok_restart and not self.stop_flag.is_set():
                try:
                    os.remove(os.path.join(BASE_DIR, "복구중.txt"))
                except Exception:
                    pass
                self._srv_log("▶ 서버 복구 끝 → 시나리오2부터 다시 시작")
                self.ui(lambda: self._run_chain("s2"))
            else:
                self.ui(lambda: self.set_status("정지됨", "#dfe6e9"))

    def _owner(self):
        return "노트북" if getattr(self, "_pc_mode", "데스크탑용") == "노트북용" else "PC"

    def _save_start_no(self):
        """시작 순번 저장: 다음 계정부터 이 번호로 시작 (돌리는 중이면 바로 적용, 다시 켜도 유지)"""
        try:
            n = max(1, int(str(self.start_no_var.get()).strip()))
        except Exception:
            messagebox.showinfo("시작 순번", "숫자를 넣어 주세요.", parent=self.root)
            return
        last_no_save(n - 1, "(직접지정)")      # 마지막 = n-1 로 저장 → 다시 켜도 n번부터 (오늘 날짜로 저장돼 새 날 순번 다시 매기기도 안 함)
        self._start_no = n
        self._force_no = n
        self.start_no_var.set(str(n))
        self._refresh_last_no()
        try:
            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + f"💾 시작 순번 {n}번 저장"
                        + (" → 지금 계정 끝나면 그 번호부터" if self.running else "") + "\n")
        except Exception:
            pass
        if self.running:
            self._requeue = True
            self.set_status(f"💾 시작 순번 {n}번 저장 → 지금 계정 끝나면 {n}번부터", "#55efc4")
        else:
            self.set_status(f"💾 시작 순번 {n}번 저장 → 시작하면 {n}번부터", "#55efc4")

    def _refresh_last_no(self):
        try:
            n, i = last_no_load()
            self.last_no_var.set(f"마지막: {n}번 {i}" if n else "마지막: 없음")
        except Exception:
            pass

    def _load_acc_queue(self):
        """시나리오2: accounts.csv의 계정 목록 (오늘 이미 끝낸 계정은 빼고)"""
        done_today = set()
        day0 = game_day_start()
        if os.path.exists(S2_LOG_CSV):
            try:
                with open(S2_LOG_CSV, encoding="utf-8-sig") as f:
                    for row in csv.reader(f):
                        if len(row) < 3:
                            continue
                        if "로그인 실패" in row[2]:
                            done_today.add(row[1])          # 아이디/비번 틀린 계정은 계속 건너뜀
                        elif _parse_ts(row[0]) >= day0 and ("완료" in row[2] or "인식 실패" in row[2]):
                            done_today.add(row[1])          # 오늘 이미 한 계정
            except Exception:
                pass
        dropped = acc_drop_listed()                 # 뺄계정.txt에 적은 계정은 빼기
        out, seen = [], set(dropped)
        skipped_bad = 0
        other = 0
        me = self._owner()
        # 계정나눔.txt 에 '같이' → 노트북이 PC 담당 계정도 함 (PC는 앞번호부터, 노트북은 PC 계정을 뒷번호부터)
        share = False
        allmine = False
        if True:
            # 지금은 PC를 안 돌림 → 노트북이 담당 상관없이 전부 순번대로 함
            # (나중에 다시 PC와 나눠 하려면 계정나눔.txt 첫 줄에 '나눠서', PC 계정을 뒷번호부터 같이 하려면 '같이')
            mode = ""
            try:
                with open(os.path.join(BASE_DIR, "계정나눔.txt"), encoding="utf-8-sig") as f:
                    for l in f:
                        l = l.strip()
                        if l and not l.startswith("#"):
                            mode = l
                            break
            except Exception:
                mode = ""
            share = me == "노트북" and mode.startswith("같이")
            allmine = not (mode.startswith("같이") or mode.startswith("나눠서"))
        other_out = []
        # [💾 저장]으로 직접 정한 순번: 그 번호부터는 오늘 이미 한 계정도 다시 함 (그 번호부터 '그대로' 시작)
        force = int(getattr(self, "_force_no", 0) or 0)
        self._force_no = 0
        if force > 0:
            try:
                _h, _b = acc_table_load()
                _ni = _h.index("순번") if "순번" in _h else None
                _di = _h.index("담당") if "담당" in _h else None
                _row = next((r for r in _b if _ni is not None and _int_or(r[_ni], 0) == force), None)
                if _row is None:
                    _msg = f"💾 {force}번 계정이 accounts.csv에 없음 → 그 뒤 번호부터"
                elif _di is not None and _row[_di].strip() and _row[_di].strip() != me and not allmine:
                    _msg = f"💾 {force}번({_row[1]})은 '{_row[_di].strip()}' 담당 계정이라 이 PC({me})는 안 함 → 그 뒤 {me} 담당 번호부터"
                else:
                    _msg = f"💾 저장한 순번 {force}번({_row[1]})부터 시작 (오늘 한 계정도 다시 함)"
                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + _msg + "\n")
            except Exception:
                pass
        if os.path.exists(ACCOUNTS_CSV):
            with open(ACCOUNTS_CSV, encoding="utf-8-sig") as f:
                vi = ni = di = None
                for row in csv.reader(f):
                    if row and len(row) > 1 and row[1] == "아이디":
                        vi = row.index("유효") if "유효" in row else None
                        ni = row.index("순번") if "순번" in row else None
                        di = row.index("담당") if "담당" in row else None
                        continue
                    is_other = di is not None and len(row) > di and row[di].strip() and row[di].strip() != me \
                        and not allmine
                    if is_other and not share and row[1] not in seen:
                        seen.add(row[1])
                        other += 1                 # 다른 PC 담당 계정
                        continue
                    if len(row) < 3 or row[1] in ("아이디", "") or row[1] in seen:
                        continue
                    seen.add(row[1])
                    lv = row[5] if len(row) > 5 else ""
                    res = row[4] if len(row) > 4 else ""
                    if getattr(self, "_s2_skip", {}).get(row[1]) == game_day_start():
                        continue                   # 오늘 '이미 실행 중'이었던 계정
                    if vi is not None and len(row) > vi and row[vi].strip().upper() == "N":
                        skipped_bad += 1           # 유효 N (로그인 실패·이미 실행 중) → 뺌
                        continue
                    if not lv and (_signup_not_done(res, self.steps) or "로그인 실패" in res):
                        skipped_bad += 1           # 가입이 안 된 계정 → 로그인 시도 안 함
                        continue
                    _no = _int_or(row[ni], 0) if ni is not None and len(row) > ni else 0
                    _forced = force > 0 and _no >= force and not is_other and "로그인 실패" not in res
                    if _forced or (row[1] not in done_today and not acc_done_today(row[1])):
                        (other_out if is_other else out).append(
                            {"id": row[1], "pw": row[2], "name": row[3] if len(row) > 3 else "",
                             "no": _no, "_ord": len(out) + len(other_out), "_other": bool(is_other)})
        # 순번대로 (순번 없는 건 맨 뒤) → '시작 순번'부터, 앞번호 중 안 한 건 맨 뒤로
        out.sort(key=lambda a: (a["no"] <= 0, a["no"], a["_ord"]))
        st = getattr(self, "_start_no", 0) or 0
        if st > 0:
            out = [a for a in out if a["no"] >= st or a["no"] <= 0] + [a for a in out if 0 < a["no"] < st]
            out.sort(key=lambda a: (0 if a["no"] >= st else (2 if a["no"] <= 0 else 1)))   # 안정 정렬: 순서 유지
        if other_out:
            # PC 담당 계정: 내 계정 다 한 뒤, 뒷번호부터 (PC는 앞번호부터 하니까 서로 안 겹치게)
            other_out.sort(key=lambda a: (a["no"] <= 0, -a["no"]))
            out = out + other_out
        try:
            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + f"시나리오2 할 계정 {len(out)}개 ("
                        + (f"담당 상관없이 전부 이 PC({me})가 함" if allmine else f"{me} 담당")
                        + (f", 다른 PC 담당 {other}개 뺌" if other else "")
                        + (f", 그중 PC 담당 {len(other_out)}개 같이 함 (뒷번호부터)" if share else "")
                        + (f", {out[0]['no']}번부터" if out and out[0].get("no") else "") + ")\n")
        except Exception:
            pass
        if skipped_bad:
            try:
                with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + f"건너뛴 계정 {skipped_bad}개 (가입 전에 멈춤·유효 N)\n")
            except Exception:
                pass
        return out

    def _log_s2(self, acc, result):
        new = not os.path.exists(S2_LOG_CSV)
        try:
            with open(S2_LOG_CSV, "a", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["시각", "아이디", "결과"])
                w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), acc["id"], result])
        except PermissionError:
            pass

    def _log_account(self, acc, result):
        try:
            with _ACC_LOCK:
                head, body = acc_table_load()
                col = _today_col()
                if col not in head:
                    head.append(col)
                    for r in body:
                        r.append("N")
                _now = time.strftime("%Y-%m-%d %H:%M:%S")
                row = [_now, acc["id"], acc["pw"], acc["name"], result,
                       str(acc.get("_level", "")), _now] + ["N"] * (len(head) - 7)
                for _c in ("순번", "담당", "유효"):
                    if _c in head:
                        row[head.index(_c)] = ""
                if "순번" in head:
                    _ni = head.index("순번")
                    row[_ni] = str(max([_int_or(r[_ni], 0) for r in body] + [0]) + 1)
                if "담당" in head:
                    row[head.index("담당")] = self._owner()
                if acc.get("_attended"):
                    row[head.index(col)] = "Y"
                old = next((r for r in body if r[1] == acc["id"]), None)
                if old is None:
                    body.append(row)
                else:
                    # 같은 아이디가 이미 있음 (F9로 이어서 등) → 새 줄 안 만들고 그 줄을 고침
                    old[2], old[3], old[4] = acc["pw"], acc["name"] or old[3], result
                    if acc.get("_level", ""):
                        old[5] = str(acc["_level"])
                    old[6] = _now
                    if acc.get("_attended"):
                        old[head.index(col)] = "Y"
                acc_table_save(head, body)
        except PermissionError:
            self.ui(lambda: messagebox.showwarning("기록 실패", "accounts.csv가 엑셀에서 열려 있어 기록하지 못했습니다.\n"
                                                           f"{acc['id']} / {acc['pw']} / {acc['name']}"))

    def _worker(self, steps, templates, cfg, from_index=0, resume_acc=None):
        loop = 0
        error = None
        acc_queue = None
        self._queue_day = None
        global EXTRA_SCALES
        # 노트북 전용 그림(images_노트북)이 있으면 그걸 쓰고, 없을 때만 1.25배로 다시 찾기
        EXTRA_SCALES = [1.25] if (getattr(self, "_pc_mode", "데스크탑용") == "노트북용" and not lap_info()) else []
        fail_streak = 0
        steps_have_smart = any(st.get("type") == "smart" for st in steps)
        self._last_cfg = cfg
        self._srv_flag = False
        self._srv_recover = False
        try:
            # 업데이트·재시작 전에 하던 계정 게임 창이 남아 있으면 기억해 둠 → 첫 계정 전에 끔 (창 3개 방지)
            if sys.platform == "win32" and not getattr(self, "_client_hwnd", None):
                import ctypes
                from ctypes import wintypes
                _h = int(open(os.path.join(BASE_DIR, "새창.txt")).read().strip())
                _u = ctypes.windll.user32
                if _h and _u.IsWindow(_h) and _h in self._list_lineage_hwnds():
                    _rc = wintypes.RECT()
                    _u.GetWindowRect(_h, ctypes.byref(_rc))
                    try:
                        _bp = tuple(int(v) for v in open(os.path.join(BASE_DIR, "받는창위치.txt"),
                                                         encoding="utf-8").read().strip().split(","))[:2]
                    except Exception:
                        _bp = None
                    if not _bp or abs(_rc.left - _bp[0]) > 20 or abs(_rc.top - _bp[1]) > 20:
                        self._client_hwnd = _h
                        self._srv_log("🧹 재시작 전에 하던 계정 게임 창이 남아 있음 → 첫 계정 전에 끔")
        except Exception:
            pass
        try:
            if sys.platform == "win32":
                self._client_hwnd = getattr(self, "_client_hwnd", None)
        except Exception:
            pass
        try:
            while not self.stop_flag.is_set():
                loop += 1
                if cfg["repeat"] and loop > cfg["repeat"]:
                    break
                first = loop == 1 and from_index > 0
                _s2_wait = False
                if (cfg.get("acc_source") != "csv" and getattr(self, "_chain_on", True)
                        and (loop == 1 or time.time() - getattr(self, "_s2_chk_t", 0) > 300)):
                    # 시나리오1(새 계정) 중이라도 오늘 할 시나리오2 계정이 있으면 시나리오2 먼저
                    # (업데이트·재시작으로 '시나리오2에서 넘어왔다'는 기억이 없어져도 05시 지나면 시나리오2로 돌아가게)
                    self._s2_chk_t = time.time()
                    _fk = getattr(self, "_force_no", 0)
                    try:
                        _s2_wait = len(self._load_acc_queue()) > 0
                    except Exception:
                        _s2_wait = False
                    self._force_no = _fk
                if TUTORIAL_BLOCKED and cfg.get("acc_source") != "csv" and loop == 1:
                    _s2_wait = True          # 튜토리얼 막아 둠 → 시나리오1(새 계정 만들기)은 안 하고 시나리오2로
                if (cfg.get("acc_source") != "csv" and (getattr(self, "_chain_on", True) or TUTORIAL_BLOCKED)
                        and (_s2_wait or (getattr(self, "_chain_mode", "") == "s1"
                                          and game_day_start() != getattr(self, "_chain_day", None)))):
                    # 시나리오2에서 넘어온 새 계정 만들기 중 → 05시 지남 → 다시 시나리오2 (기존 계정 다이아)
                    self._chain_next = "s2"
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + (("⏭ 새 계정 만들기(튜토리얼)는 막아 둠 → 시나리오2(기존 계정 다이아)로" if TUTORIAL_BLOCKED else
                                                                   "🔁 오늘 할 시나리오2 계정이 남아 있음 → 새 계정 만들기 멈추고 시나리오2(기존 계정 다이아)로")
                                                                  if _s2_wait else "🌅 05시 지남 → 시나리오2(기존 계정 다이아)로 돌아감") + "\n")
                    except Exception:
                        pass
                    break
                if getattr(self, "_upd_pending", False):
                    # 업데이트 기다리는 중 → 계정 하나 끝난 지금 멈춤 (게임 창이 안 남게)
                    self.stop_flag.set()
                    break
                if loop == 1:
                    acc_ensure_today()            # accounts.csv에 오늘 날짜 칸(N) 만들기
                if cfg.get("acc_source") == "csv":
                    if acc_queue is None:
                        acc_queue = self._load_acc_queue()
                        n_total = len(acc_queue)
                    _day = game_day_start()
                    if getattr(self, "_queue_day", None) not in (None, _day):
                        # 오전 5시가 지나 새 날 → 오늘 날짜 칸(N) 만들고 계정 목록 다시 읽기
                        acc_ensure_today()
                        self._start_no = 1                 # 새 날 → 1번부터 다시
                        if acc_renumber_by_access():       # 오래 접속 안 한 순으로 순번 다시
                            self.ui(lambda: (self.start_no_var.set("1"), self._refresh_last_no()))
                        acc_queue = self._load_acc_queue()
                        n_total = len(acc_queue)
                        try:
                            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                f.write(time.strftime("%H:%M:%S ") + f"🌅 05시 지남 → 새 날 · 할 계정 {n_total}개 다시 불러옴\n")
                        except Exception:
                            pass
                    self._queue_day = _day
                    if not acc_queue:
                        acc_queue = self._load_acc_queue()      # 그 사이 새로 생긴 계정이 있으면 이어서
                    if not acc_queue and getattr(self, "_chain_on", True) and not TUTORIAL_BLOCKED:
                        # 오늘 할 계정 다 끝냄 → 시나리오1(새 계정 만들기)로 넘어감 (05시 되면 다시 시나리오2)
                        self._chain_next = "s1"
                        self._chain_day = _day
                        try:
                            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                f.write(time.strftime("%H:%M:%S ") + "시나리오2 오늘 계정 다 끝냄 → 시나리오1(새 계정 만들기)로 넘어감\n")
                        except Exception:
                            pass
                        break
                    if not acc_queue:
                        # 오늘 할 계정 다 끝냄 → 다음 오전 5시까지 기다렸다가 다시 시작
                        nxt = _day + 86400 + 60
                        while not self.stop_flag.is_set() and time.time() < nxt:
                            left = int(nxt - time.time())
                            self.ui(lambda l=left: self.set_status(
                                f"시나리오2: 오늘 계정 다 끝냄 → 05시까지 대기 ({l // 3600}시간 {l % 3600 // 60}분 남음, F8 정지)",
                                "#55efc4"))
                            time.sleep(min(30, max(1, left)))
                        if self.stop_flag.is_set():
                            break
                        continue
                    if getattr(self, "_requeue", False):
                        # [💾 저장]으로 시작 순번을 바꿈 → 그 번호부터 다시 줄 세움
                        self._requeue = False
                        acc_queue = self._load_acc_queue()
                        n_total = len(acc_queue)
                        if not acc_queue:
                            continue
                    acc = acc_queue.pop(0)
                    self._ensure_prev_closed()        # 지난 계정이 시간 초과 등으로 끝나 창이 남아 있으면 먼저 끔 (창 3개 방지)
                    self._client_hwnd = None
                    self._new_client_hwnd = None
                    self._ensure_receiver(cfg)        # 통장 창이 없으면(서버 리부트 등) 먼저 로그인
                    self._create = False
                    acc.setdefault("name", "")
                    try:
                        self._dismiss_error_popups()
                    except Exception:
                        pass
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + f"👤 {acc.get('no') or ''}번 {acc['id']} 시작"
                                    + (" (PC 담당 계정)" if acc.get("_other") else "")
                                    + f" · 남은 계정 {len(acc_queue)}개\n")
                    except Exception:
                        pass
                    if acc.get("no") and not acc.get("_other"):
                        # 이 계정 시작 = 마지막 순번 (끊고 다시 켜면 다음 번호부터)
                        last_no_save(acc["no"], acc["id"])
                        self.ui(lambda a=acc: (self.last_no_var.set(f"마지막: {a['no']}번 {a['id']}"),
                                               self.start_no_var.set(str(a["no"] + 1))))
                    self.ui(lambda a=acc, n=len(acc_queue): self.current_acc.set(
                        f"시나리오2 계정 → 아이디: {a['id']}  비번: {a['pw']}  (남은 계정 {n}개)"))
                elif first and resume_acc:
                    acc = resume_acc
                else:
                    self._ensure_prev_closed()        # 지난 계정 창이 남아 있으면 먼저 끔
                    self._client_hwnd = None          # 새 계정 → 새 게임 창을 다시 찾음
                    self._new_client_hwnd = None
                    self._ensure_receiver(cfg)        # 통장 창이 없으면 먼저 로그인
                    _nid = gen_id_kr()                  # 아이디 = ajrwn + 숫자3 + 영어1, 비번 = 아이디와 같게
                    acc = {"id": _nid, "pw": _nid, "name": gen_name()}
                    self._place_failed = False
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + f"🆕 시나리오1 새 계정 {_nid} (캐릭터 {acc['name']}) 시작\n")
                    except Exception:
                        pass
                self.last_acc = acc
                self._name_len_cfg = cfg.get("name_len", 8)
                used = bool(first and resume_acc)
                if cfg.get("acc_source") != "csv":
                    self.ui(lambda a=acc: self.current_acc.set(
                        f"현재 계정 → 아이디: {a['id']}  비번: {a['pw']}  캐릭터: {a['name']}"))
                lbl = f"{loop}/{cfg['repeat']}" if cfg["repeat"] else f"{loop}회째"
                result = "완료"
                retries = {}
                i = from_index if first else 0
                while i < len(steps):
                    s = steps[i]
                    if self.stop_flag.is_set():
                        result = f"{i + 1}단계에서 정지"
                        break
                    self.ui(lambda i=i, lbl=lbl: (
                        self.set_status(f"▶ {lbl} · {i + 1}단계  (F8 정지)", "#74b9ff"),
                        self.refresh_list(current=i, keep_sel=False)))
                    if s["type"] in ("type_id", "type_pw", "type_name"):
                        used = True
                    r = self._run_step(s, templates, cfg, acc)
                    if r is not True and r != "server_down" and getattr(self, "_srv_flag", False):
                        r = "server_down"
                    if r == "retry" and s.get("on_error") == "next_account" and s.get("_err_hit") != "s2_이미실행.png" \
                            and not s.get("_timeout") and self._server_lost_check("(로그인 실패)"):
                        r = "server_down"          # 서버 점검 중이라 로그인 안 됨 → 비번 틀림으로 적지 않음
                    elif r not in (True, "retry", "server_down") and i < 20 and self._server_lost_check(f"({i + 1}단계 실패)"):
                        r = "server_down"
                    if r == "server_down":
                        result = "서버 끊김 → 복구 뒤 다시"
                        self._srv_recover = True
                        if cfg.get("acc_source") == "csv" and acc_queue is not None:
                            acc_queue.insert(0, acc)
                        break
                    if r == "retry" and s.get("on_error") == "next_account":
                        if s.pop("_timeout", False):
                            result = f"인식 실패 ({i + 1}단계 화면 못 찾음) → 다음 계정"
                        else:
                            result = s.get("fail_text", "로그인 실패 (아이디/비번 틀림)") + " → 다음 계정"
                            hit = s.pop("_err_hit", None)
                            if hit == "s2_이미실행.png":
                                # 지금 다른 곳에서 접속 중인 계정 → 오늘(05시 전까지)은 다시 안 하고 다음 계정으로
                                result = "이 계정 게임이 이미 실행 중 → 다음 계정 (오늘은 건너뜀)"
                                self._s2_skip = getattr(self, "_s2_skip", {})
                                self._s2_skip[acc["id"]] = game_day_start()
                            elif cfg.get("acc_source") == "csv" and "로그인 실패" in result:
                                acc_set_valid(acc["id"], "N")      # 비번 틀림 → 시나리오2에서 빼기
                        break
                    if r == "retry":
                        retries[i] = retries.get(i, 0) + 1
                        if retries[i] > s.get("max_retries", 10):
                            r = f"캐릭터 생성을 {s.get('max_retries', 10)}번 다시 했지만 실패"
                        else:
                            # 새 이름으로 (한글 이름이 3번 안 되면 → 영어 이름으로 바꿈: 붙여넣기가 안 먹는 경우 대비)
                            acc["name"] = gen_name() if retries[i] <= 3 else gen_name_en(cfg["name_len"])
                            self.ui(lambda a=dict(acc), n=retries[i]: self.current_acc.set(
                                f"현재 계정 → 아이디: {a['id']}  비번: {a['pw']}  캐릭터: {a['name']}  (재시도 {n})"))
                            target = next((j for j, st in enumerate(steps) if st["type"] in IMAGE_STEPS
                                           and st.get("image") == s.get("goto_image")), None)
                            i = target if target is not None else i
                            if s.pop("_clicked_field", False) and target is not None:
                                i = target + 1      # 이름 칸은 이미 눌렀음 → 지우기부터
                            continue
                    if r is not True and r != "retry" and r != "stuck_next" and cfg.get("acc_source") != "csv" \
                            and steps_have_smart:
                        # 시나리오1: 단계가 실패하면 그 상태로 다음 단계를 누르면 엉뚱한 화면을 누름
                        # → 화면 저장 → 새 게임 창 끄기 → 새 계정으로 처음부터 (연속 5번 실패면 멈춤)
                        try:
                            with mss.mss() as _sc:
                                _raw = np.array(_sc.grab(_sc.monitors[0]))
                            self._save_stuck((None, 0, 0, {"raw": _raw}), f"{i + 1}단계실패",
                                             os.path.join(BASE_DIR, "실행기록.txt"))
                        except Exception:
                            pass
                        fail_streak += 1
                        try:
                            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                f.write(time.strftime("%H:%M:%S ") + f"⚠ 시나리오1 {i + 1}단계 실패 ({s.get('memo') or s.get('image', '')}): {r}"[:220]
                                        + f" → 게임 끄고 새 계정 (연속 {fail_streak}번째)\n")
                        except Exception:
                            pass
                        if fail_streak >= 5:
                            error = f"연속 {fail_streak}번 실패 ({i + 1}단계: {r}) → 멈춤. 막힘기록 폴더 확인"
                            result = f"{i + 1}단계 실패"
                            self.stop_flag.set()
                            break
                        self._close_new_client()
                        result = f"{i + 1}단계 실패 → 게임 끄고 새 계정으로 다시 ({r})"[:150]
                        break
                    if r is not True and cfg.get("keep_going") and not steps_have_smart:
                        # 실패해도 멈추지 않고 다음 단계로
                        self.ui(lambda i=i, r=r: self.set_status(f"⚠ {i + 1}단계 건너뜀: {r}"[:120], "#ffeaa7"))
                        r = True
                    if r is not True and r not in ("retry", "stuck_next", "lv1_block"):
                        # 단계 실패 순간 화면도 막힘기록에 저장
                        try:
                            with mss.mss() as _sc:
                                _raw = np.array(_sc.grab(_sc.monitors[0]))
                            self._save_stuck((None, 0, 0, {"raw": _raw}), f"{i + 1}단계실패",
                                             os.path.join(BASE_DIR, "실행기록.txt"))
                        except Exception:
                            pass
                    if r == "lv1_block":
                        self._close_new_client()
                        result = "Lv1·캐릭터 없음 → 튜토리얼 막아 둠 (건너뜀)"
                        try:
                            with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                                f.write(time.strftime("%H:%M:%S ") + f"⏭ {acc.get('id')}: Lv1(또는 캐릭터 없음) → 튜토리얼은 막아 둠 → 게임 끄고 다음 계정\n")
                        except Exception:
                            pass
                        break
                    if r == "stuck_next":
                        result = f"{i + 1}단계에서 2분 넘게 막힘 → 게임 끄고 다음 계정 (막힘기록 폴더 참고)"
                        if cfg.get("acc_source") != "csv":
                            fail_streak += 1
                            if fail_streak >= 5:
                                error = f"연속 {fail_streak}번 막힘 ({i + 1}단계) → 멈춤. 막힘기록 폴더 확인"
                                self.stop_flag.set()
                        if cfg.get("acc_source") == "csv" and acc_queue is not None and acc.get("_tries", 0) < 1:
                            acc["_tries"] = acc.get("_tries", 0) + 1
                            acc_queue.append(acc)           # 이 계정은 맨 뒤에서 한 번 더
                            result += " · 나중에 한 번 더"
                        break
                    if r is not True and cfg.get("acc_source") == "csv":
                        # 시나리오2: 한 계정이 막혀도 멈추지 않고 → 열린 새 게임 창 끄고 다음 계정으로
                        self._close_new_client()
                        result = f"{i + 1}단계 실패 → 게임 끄고 다음 계정"
                        if acc_queue is not None and acc.get("_tries", 0) < 1:
                            acc["_tries"] = acc.get("_tries", 0) + 1
                            acc_queue.append(acc)
                            result += " · 나중에 한 번 더"
                        self._log_line(f"⚠ {acc.get('id')} {i + 1}단계 실패: {r}") if hasattr(self, "_log_line") else None
                        break
                    if r is not True:
                        error = f"{loop}회째 {i + 1}단계 실패: {r}"
                        result = f"{i + 1}단계 실패"
                        self.stop_flag.set()
                        break
                    if not self._wait(cfg["step_gap"]):
                        result = f"{i + 1}단계 후 정지"
                        break
                    i += 1
                if result == "완료":
                    fail_streak = 0
                if result == "완료" and cfg.get("acc_source") != "csv":
                    acc["_level"] = 80              # 시나리오1 한 바퀴 끝 = 프리패스로 80
                if cfg.get("acc_source") == "csv":
                    self._log_s2(acc, result)
                    if "로그인 실패" in result:
                        # 계정현황에서도 보이게 (다음부터는 자동으로 건너뜀)
                        acc_set_result(acc["id"], "로그인 실패 (가입 안 됐거나 비번 다름)")
                elif used and _signup_not_done(result, self.steps):
                    # 회원가입 버튼까지 못 감 → 서버에 없는 계정이라 accounts.csv에 안 적음
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + f"가입 전에 멈춤 → accounts.csv에 안 적음 ({acc['id']} · {result})\n")
                    except Exception:
                        pass
                elif used:
                    self._log_account(acc, f"[{from_index + 1}단계부터 이어서] {result}" if first else result)
                    try:
                        with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                            f.write(time.strftime("%H:%M:%S ") + f"🆕 시나리오1 {acc['id']} 결과: {result}"[:220] + "\n")
                    except Exception:
                        pass
                if self.stop_flag.is_set() or getattr(self, "_srv_recover", False):
                    break
                if not cfg["repeat"] or loop < cfg["repeat"]:
                    if not self._wait(cfg["loop_gap"]):
                        break
        except Exception as e:
            error = f"오류: {e}"
        finally:
            self.running = False
            if error:
                try:
                    with open(os.path.join(BASE_DIR, "실행기록.txt"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%H:%M:%S ") + f"⛔ 매크로 멈춤: {error}"[:250] + "\n")
                except Exception:
                    pass
            stopped = self.stop_flag.is_set()

            nxt_chain = getattr(self, "_chain_next", None)
            self._chain_next = None

            srv = getattr(self, "_srv_recover", False) and not stopped and not error
            self._srv_recover = False

            def done():
                self.refresh_list(keep_sel=False)
                if srv:
                    threading.Thread(target=self._recover_server, daemon=True).start()
                    return
                if nxt_chain and not stopped and not error:
                    self._run_chain(nxt_chain)
                    return
                if error:
                    self.set_status("실패해서 멈춤", "#ff7675")
                    messagebox.showwarning("멈춤", error)
                else:
                    self.set_status("정지됨" if stopped else "완료", "#dfe6e9" if stopped else "#55efc4")
            self.ui(done)

    # ================= 파일 =================
    def save(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", initialdir=BASE_DIR,
                                            initialfile=os.path.basename(getattr(self, "cur_path", "") or "시나리오.json"),
                                            filetypes=[("시나리오", "*.json")])
        if not path:
            return
        data = {"version": 2, "steps": self.steps, "account_source": getattr(self, "acc_source", "random"),
                "settings": {k: getattr(self, k).get() for k in
                             ("repeat", "step_gap", "loop_gap", "id_prefix", "id_len", "pw_len",
                              "name_len", "type_mode", "cap_delay", "keep_going")}}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        self.set_status("저장 완료", "#55efc4")

    def load(self, path=None):
        if self.running:
            return
        path = path or filedialog.askopenfilename(initialdir=BASE_DIR, filetypes=[("시나리오", "*.json")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            self.steps = [s for s in data["steps"] if s.get("type") in STEP_NAMES]
            self.cur_path = path
            self.acc_source = data.get("account_source", "random")
            for n, fn in SCENARIOS:
                if os.path.basename(path) == fn and hasattr(self, "scen_var"):
                    self.scen_var.set(n)
            last_launch = None
            for st in self.steps:
                # 접속기·가입창 좌표 클릭 → 접속기 위치 기준 (애니메이션 클릭은 게임 창 기준이라 제외)
                if st.get("type") == "click_pos" and "애니메이션" not in st.get("memo", ""):
                    st["launcher_rel"] = True
                    last_launch = st
                # 해상도: 1280x720 대신 800x450
                if st.get("image") == "14c_1280x720.png" and img_exists("14c_800x450.png"):
                    st["image"] = "14c_800x450.png"
            if last_launch is not None:
                last_launch["snap_before"] = True       # 마지막 접속기 클릭 = '접속하기' → 직전 창 목록 기억
            if self.acc_source == "csv" or os.path.basename(path).startswith("시나리오2"):
                # 시나리오2: 시나리오1의 출석/튜토리얼/마무리 단계가 섞여 들어갔으면 빼기
                self.acc_source = "csv"
                self.steps = [st for st in self.steps if not (st.get("type") == "smart" and
                              any(k in st.get("memo", "") for k in ("튜토리얼", "마무리", "출석 다이아", "ewfw거래")))]
                # 캐릭터 선택 화면에서 Lv80인지 확인 → Lv80: 시나리오2 규칙(출석·우편·거래) / Lv1: 시나리오1의 출석→튜토리얼→마무리→거래
                _ni = next((i for i, st in enumerate(self.steps) if st.get("image") == "s2_noclass.png"), None)
                if _ni is not None and not any(st.get("only_if") == "create" for st in self.steps):
                    self.steps[_ni]["on_error_create"] = True
                    self.steps[_ni]["memo"] = "'클래스를 선택해 주세요' = 캐릭터 없음 → 사신 만들기"
                    _name_chk = {"type": "check_error", "memo": "이름 생성 실패면 새 이름으로 다시",
                                 "image": "13c_에러메시지.png", "ok_image": "14e_입장하기_720.png",
                                 "dismiss_image": "13d_에러_닫기.png", "goto_image": "13_캐릭터이름칸.png",
                                 "timeout": 20, "threshold": 0.85, "max_retries": 10, "timeout_retry": True}
                    if img_exists("s1_이름에러.png"):
                        _name_chk.update(image="s1_이름에러.png", err_threshold=0.78,
                                         err_scales=[1.0, 1.01, 0.99, 1.02, 0.98], field_dx=5, field_dy=61)
                    _cs = [
                        {"type": "click", "memo": "(캐릭터 없음) 사신 선택", "image": "11_사신.png", "timeout": 60,
                         "threshold": 0.85, "clicks": 1, "offset_x": 0, "offset_y": 0},
                        {"type": "click", "memo": "(캐릭터 없음) 확인 버튼", "image": "12_확인버튼.png", "timeout": 20,
                         "threshold": 0.85, "clicks": 1, "offset_x": 0, "offset_y": 0},
                        {"type": "click", "memo": "(캐릭터 없음) 캐릭터 이름 칸", "image": "13_캐릭터이름칸.png", "timeout": 20,
                         "threshold": 0.85, "clicks": 1, "offset_x": -10, "offset_y": 0},
                        {"type": "clear", "memo": "남아있는 내용 전체 삭제", "count": 30},
                        {"type": "type_name", "memo": "랜덤 캐릭터명 (한글)"},
                        {"type": "click", "memo": "(캐릭터 없음) 캐릭터명 확인", "image": "13b_캐릭터명_확인.png", "timeout": 20,
                         "threshold": 0.85, "clicks": 1, "offset_x": 3, "offset_y": -2},
                        _name_chk,
                        {"type": "click", "memo": "(캐릭터 없음) 입장하기", "image": "14e_입장하기_720.png", "timeout": 30,
                         "threshold": 0.85, "clicks": 1, "offset_x": 5, "offset_y": 3},
                    ]
                    for _c in _cs:
                        _c["only_if"] = "create"
                        _c["group"] = "캐릭터 없음 → 사신 만들기"
                    self.steps[_ni + 1:_ni + 1] = _cs
                for _i, st in enumerate(self.steps):
                    # 입장 애니메이션은 Lv80도 뜸 → 레벨 상관없이, 게임 화면 보일 때까지 눌러서 넘김
                    if st.get("type") == "click_pos" and "애니메이션" in st.get("memo", "") and st.get("rel"):
                        st.pop("only_if", None)
                        st["until_hud"] = True
                        st["timeout"] = 35
                        st["memo"] = "입장 애니메이션 넘기기 (게임 화면이 4초 계속 보일 때까지, 없으면 1.5초마다 클릭)"
                        if _i + 1 < len(self.steps) and self.steps[_i + 1].get("type") == "sleep":
                            self.steps[_i + 1].pop("only_if", None)
                            self.steps[_i + 1]["seconds"] = 0.3
                    if st.get("image") == "s2_enter.png":
                        st["detect_lv80"] = True
                    if st.get("type") == "smart":
                        st["only_if"] = "lv80"
                        st.setdefault("group", "Lv80: 출석 · 우편함 · ewfw 거래")
                upgraded = ""
                try:
                    with open(os.path.join(BASE_DIR, "튜토리얼규칙.json"), encoding="utf-8") as f:
                        _tut = json.load(f)
                    for w in _tut.get("steps", []):
                        _st = json.loads(json.dumps(w["step"], ensure_ascii=False))
                        _st["only_if"] = "lv1"
                        _st["group"] = "Lv1: " + _st.get("group", w["key"])
                        self.steps.append(_st)
                    upgraded = "Lv1 계정은 시나리오1 순서로 이어서 진행"
                except Exception:
                    pass
            else:
                upgraded = self._apply_tutorial_rules()
                for st in self.steps:
                    # 해상도 바꾸기: 바로 앞에서 누른 새 게임 창 안의 ≡ 메뉴만 (본캐·ewfw 창 X)
                    if st.get("image", "")[:4] in ("14a_", "14b_", "14c_", "14d_"):
                        st["skip_if_small"] = True
                        # ≡만 '새 게임 창 안'에서 찾음 (다른 창에도 ≡가 있어서)
                        # 게임 해상도·1280x720·저장은 ≡를 누른 뒤 열리는 메뉴/설정판이라 하나뿐 → 화면 전체에서
                        # (설정판은 게임 창 오른쪽 밖으로 튀어나와서 '창 안'으로 제한하면 못 누름)
                        is_menu = st.get("image", "").startswith("14a_")
                        st["same_window"] = is_menu
                        st["activate_first"] = is_menu
                        st["close_panel_after"] = st.get("image", "").startswith("14d_")
                        if st.get("image", "").startswith("14d_"):
                            st["pre_wait"] = 3.0          # 800x450 누르고 3초 뒤에 저장
                            # 800x450을 누르면 바로 창이 줄고 설정판이 닫히는 경우가 있음 → 저장이 없으면 그냥 다음으로
                            st["type"] = "click_if"
                            st["timeout"] = 4
                    # '화면을 터치해주세요': 큰 글자 또는 작은 글자(이미 1280x720) 둘 다 인정
                    if st.get("image") == "09_화면터치.png":
                        st["alt_images"] = ["s2_touch.png", "s2_touch2.png"]
                        st["activate"] = True
                        st["reclick_gap"] = 1.0
                        st["scales"] = [1.0, 1.1, 1.15, 1.2, 1.25, 1.3, 0.9]
                        st["threshold"] = min(float(st.get("threshold", 0.8)), 0.75)
                    # 입장 후 애니메이션 넘기기: 고정 화면 좌표 → 게임 창 안 위쪽 빈 곳 (창 위치가 바뀌어도 OK)
                    if st.get("type") == "click_pos" and "애니메이션" in st.get("memo", ""):
                        if "②" in st.get("memo", ""):
                            # 두 번째 클릭은 캐릭터를 움직이게 해서 뺌 (애니메이션은 한 번만 누르면 넘어감)
                            st.clear()
                            st.update({"type": "sleep", "seconds": 0.5, "memo": "애니메이션 클릭 ② 뺌 (한 번만 누름)"})
                        else:
                            # 캐릭터(화면 가운데) 기준 7시 방향 조금 아래 → 눌러도 거의 안 움직임
                            st["rel"] = [0.44, 0.6]
                    # 캐릭터 이름: 성공/에러 둘 다 안 보이면 → 창 닫고 새 이름으로 다시
                    if st.get("type") == "check_error" and st.get("goto_image") == "13_캐릭터이름칸.png":
                        st["timeout_retry"] = True
                        # '잘못된 캐릭터명입니다' 빨간 글자만 보고 판단 (칸 안 이름은 매번 달라서)
                        if img_exists("s1_이름에러.png"):
                            st["image"] = "s1_이름에러.png"
                            st.update(err_threshold=0.78, err_scales=[1.0, 1.01, 0.99, 1.02, 0.98],
                                      field_dx=5, field_dy=61)
            # '화면을 터치해 주세요': 글자가 늦게 뜸 → 해상도 바꾸고 창 옮긴 뒤에, 새 창 안에서 확인하고 터치
            ti = next((i for i, st in enumerate(self.steps) if st.get("image") == "09_화면터치.png"
                       and st.get("type") in IMAGE_STEPS), None)
            if ti is not None:
                old = self.steps.pop(ti)
                self.steps.insert(ti, {"type": "touch_new", "pre_wait": 0.5, "timeout": 180,
                                       "memo": old.get("memo") or "'화면을 터치해 주세요' (새 창 안에서 확인 후 터치)"})
            if not any(st.get("type") == "place_client" for st in self.steps):
                k = next((i for i, st in enumerate(self.steps) if st.get("image", "").startswith("14d_")), None)
                if k is not None:
                    self.steps.insert(k + 1, {"type": "place_client", "memo": "새 게임 창을 모니터 위쪽 가운데로 옮기기"})
            # 화면 터치 단계는 창 옮기기 바로 뒤로
            ti = next((i for i, st in enumerate(self.steps) if st.get("type") == "touch_new"), None)
            pi = next((i for i, st in enumerate(self.steps) if st.get("type") == "place_client"), None)
            if ti is not None and pi is not None and ti < pi:
                self.steps.insert(pi, self.steps.pop(ti))
            for st in self.steps:
                if st["type"] == "clear":
                    st["count"] = 14        # 아이디·비번 8자 → 14번이면 충분 (Ctrl+A·Del도 먼저 함)
                # 시나리오2 '화면 터치'·'캐릭터 없음' 확인: 새 게임 창 안에서만 (로딩 1분 넘게 걸려도 기다림)
                if st["type"] == "check_error" and st.get("image") in ("09_화면터치.png", "s2_noclass.png"):
                    st["in_new_window"] = True
                    st["timeout"] = max(float(st.get("timeout", 20)), 180)
                if st["type"] == "watch":
                    for r in st.get("rules", []):
                        norm_rule(r)
            for k, v in data.get("settings", {}).items():
                if hasattr(self, k):
                    getattr(self, k).set(v)
            self.refresh_list(keep_sel=False)
            self.set_status("불러오기 완료" + (f" · {upgraded}" if upgraded else ""), "#55efc4")
            if self.acc_source == "csv":
                self.root.title(f"매클 ver.{APP_VERSION} — {os.path.basename(path)} (accounts.csv 계정 사용)")
            elif upgraded:
                self.root.title(f"매클 ver.{APP_VERSION} — {upgraded}")
            else:
                self.root.title(f"매클 ver.{APP_VERSION} — ⚠ 튜토리얼규칙.json 없음 (예전 규칙)")
        except Exception as e:
            messagebox.showerror("불러오기 실패", str(e))

    def _apply_tutorial_rules(self):
        """폴더에 '튜토리얼규칙.json'이 있으면 튜토리얼/마무리(스마트 재생) 단계를 그 규칙으로 바꿈
        (예전 시나리오가 남아 있어도 항상 최신 규칙으로 돌도록)"""
        path = os.path.join(BASE_DIR, "튜토리얼규칙.json")
        if not os.path.isfile(path):
            return ""
        try:
            with open(path, encoding="utf-8") as f:
                tut = json.load(f)
        except Exception:
            return ""
        wanted = tut.get("steps") or [{"key": "튜토리얼", "step": tut["step"]}]
        last_idx = None
        def find(key):
            return next((i for i, st in enumerate(self.steps)
                         if st.get("type") == "smart" and key in st.get("memo", "")), None)
        for wi, w in enumerate(wanted):
            key, new_step = w["key"], json.loads(json.dumps(w["step"], ensure_ascii=False))
            idx = find(key)
            if idx is None:
                later = [find(x["key"]) for x in wanted[wi + 1:]]
                later = [i for i in later if i is not None]
                if later:
                    idx = min(later)            # 뒤에 올 단계 바로 앞에
                elif last_idx is not None:
                    idx = last_idx + 1
                else:
                    idx = len(self.steps)
                self.steps.insert(idx, new_step)
            else:
                self.steps[idx] = new_step
            last_idx = idx
        return f"튜토리얼 규칙 {tut.get('version', '')} 적용"

    def show_acc_status(self):
        """계정 현황 창: 아이디 · 레벨 · 오늘/어제 출석 · 마지막 접속 (5초마다 새로고침)"""
        w0 = getattr(self, "_acc_win", None)
        if w0 is not None:
            try:
                w0.destroy()
            except Exception:
                pass
            self._acc_win = None
            return
        win = tk.Toplevel(self.root)
        self._acc_win = win
        win.title("계정 현황")
        try:
            self.root.update_idletasks()
            rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
            rw, rh = max(self.root.winfo_width(), 575), self.root.winfo_height()
            H = 685
            y = max(0, ry + rh - H)
            win.geometry(f"{rw}x{H}+{rx}+{y}")
        except Exception:
            win.geometry("575x685")
        win.attributes("-topmost", True)
        top = ttk.Frame(win)
        top.pack(fill="x", padx=6, pady=4)
        summ = tk.StringVar(value="")
        ttk.Label(top, textvariable=summ, font=("맑은 고딕", 10, "bold")).pack(side="left")
        ttk.Button(top, text="닫기", command=self.show_acc_status).pack(side="right", padx=2)
        ttk.Button(top, text="엑셀로 열기", command=self.open_accounts).pack(side="right", padx=2)
        frm = ttk.Frame(win)
        frm.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        cols = ("no", "id", "lv", "today", "yday", "last")
        tv = ttk.Treeview(frm, columns=cols, show="headings")
        heads = {"no": "#", "id": "아이디", "lv": "Lv", "today": "오늘 출석", "yday": "어제", "last": "마지막 접속"}
        widths = {"no": 36, "id": 140, "lv": 40, "today": 80, "yday": 55, "last": 160}
        for c in cols:
            tv.heading(c, text=heads[c])
            tv.column(c, width=widths[c], anchor="center", stretch=(c in ("id", "last")))
        sb = ttk.Scrollbar(frm, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tv.tag_configure("y", foreground="#00a86b")
        tv.tag_configure("n", foreground="#636e72")
        tv.tag_configure("cur", background="#dfe6e9")

        def short(ts):
            v = _parse_ts(ts)
            if not v:
                return "-"
            d = (time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")) -
                 time.mktime(time.strptime(time.strftime("%Y-%m-%d", time.localtime(v)), "%Y-%m-%d"))) // 86400
            hm = time.strftime("%H:%M", time.localtime(v))
            return f"오늘 {hm}" if d == 0 else (f"어제 {hm}" if d == 1 else time.strftime("%m/%d %H:%M", time.localtime(v)))

        def refresh():
            if getattr(self, "_acc_win", None) is not win:
                return
            try:
                head, body = acc_table_load()
                tc = _today_col()
                yc = time.strftime("%m/%d", time.localtime(game_day_start() - 86400))
                ti = head.index(tc) if tc in head else None
                yi = head.index(yc) if yc in head else None
                cur = (getattr(self, "last_acc", None) or {}).get("id")
                yview = tv.yview()
                tv.delete(*tv.get_children())
                ny = 0
                for k, r in enumerate(body, 1):
                    tod = r[ti] if ti is not None and ti < len(r) else "N"
                    yd = r[yi] if yi is not None and yi < len(r) else "-"
                    ny += tod == "Y"
                    last = r[6] if r[6] else r[0]
                    tags = ["y" if tod == "Y" else "n"] + (["cur"] if r[1] == cur else [])
                    tv.insert("", "end", values=(k, r[1], r[5] or "-", "✔ Y" if tod == "Y" else "N",
                                                 yd or "-", short(last)), tags=tags)
                tv.yview_moveto(yview[0])
                summ.set(f"전체 {len(body)}개 · 오늘 출석 {ny} · 남음 {len(body) - ny}   ({tc}, 05시 기준)")
            except Exception as e:
                summ.set(f"accounts.csv 읽기 실패: {e}")
            win.after(5000, refresh)

        def on_close():
            self._acc_win = None
            win.destroy()
        win.protocol("WM_DELETE_WINDOW", on_close)
        refresh()

    def open_accounts(self):
        if os.path.exists(ACCOUNTS_CSV) and sys.platform == "win32":
            os.startfile(ACCOUNTS_CSV)
        else:
            messagebox.showinfo("알림", "아직 만들어진 계정이 없습니다.")

    def _on_close(self):
        import traceback
        _trace("창 닫기 호출됨: " + " / ".join(l.strip().splitlines()[0] for l in traceback.format_stack()[-4:-1]))
        self.stop_flag.set()
        self.root.destroy()


def _trace(msg):
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    try:
        with open(os.path.join(BASE_DIR, "시작기록.txt"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def main():
    _trace(f"① 시작 · 파이썬 {sys.version.split()[0]} · 폴더 {BASE_DIR}")
    root = tk.Tk()
    _trace("② 창 만듦")
    app = ImageMacroApp(root)
    _trace("③ 화면 구성 완료")
    default = os.path.join(BASE_DIR, "시나리오2.json")
    _args = [a for a in sys.argv[1:] if a not in ("--setup", "--autostart", "--revive", "--hunt", "--tower")]
    path = _args[0] if _args else (default if os.path.exists(default) else None)
    if path:
        root.after(200, lambda: app.load(path))
    if "--setup" in sys.argv:
        root.after(1500, app.layout_setup)          # 화면세팅.bat → 켜자마자 화면 세팅
    if not os.path.exists(os.path.join(BASE_DIR, "받는계정.txt")) and "--autostart" not in sys.argv:
        root.after(2500, app._ask_recv_account)     # 통장 계정이 아직 없음 → 한 번 물어봄
    _rec = os.path.join(BASE_DIR, "복구중.txt")
    _resume = False
    try:
        _resume = os.path.exists(_rec) and time.time() - int(open(_rec).read().strip() or 0) < 3 * 3600
    except Exception:
        _resume = False
    if "--tower" in sys.argv:
        root.after(4000, app.start_tower)       # 업데이트 후 다시 켬 → 탑 사냥 이어서
    elif "--revive" in sys.argv:
        root.after(4000, app.start_revive)      # 업데이트 후 다시 켬 → 부활 복귀 이어서
    elif "--hunt" in sys.argv:
        root.after(4000, app.start_hunt)            # 업데이트 후 다시 켬 → 본케 사냥 이어서
    elif "--autostart" in sys.argv and _resume:
        # 서버 복구 중에 업데이트로 다시 켬 → 복구 이어서 (창은 다시 안 끔)
        root.after(4000, lambda: threading.Thread(target=app._recover_server, kwargs={"resume": True},
                                                  daemon=True).start())
    elif "--autostart" in sys.argv:
        root.after(4000, app.start)                 # 업데이트 후 다시 켬 → 하던 것 이어서 실행
    root.after(8000, app._upd_check)                # 새 버전 확인 (1분마다)
    root.after(15000, app._srv_watch)               # 서버 끊김 문구 확인 (20초마다)
    root.deiconify()
    root.lift()
    _trace("④ 창 표시 · 대기 시작")
    root.mainloop()
    _trace("⑤ 창이 닫혀서 끝남")


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        import traceback
        err = traceback.format_exc()
        try:
            with open(os.path.join(BASE_DIR, "오류기록.txt"), "w", encoding="utf-8") as f:
                f.write(err)
        except Exception:
            pass
        print(err)
        try:
            _r = tk.Tk()
            _r.withdraw()
            messagebox.showerror("프로그램 오류", err[-1500:])
        except Exception:
            pass
