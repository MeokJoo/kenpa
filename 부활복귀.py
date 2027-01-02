# -*- coding: utf-8 -*-
"""
💀 부활 복귀: 죽음 → 재시작 → 경험치 복구 → HP 회복 → NPC → 중앙 광장 텔레포터 → AUTO (+ 30분마다 5번 키 = 시간 충전석)

Eye    : 게임 화면 한 장을 보고 '지금 무슨 화면인지' 알아냄 (가로 1020 크기로 맞춰서 봄)
Revive : 매번 지금 화면을 보고 할 일을 정함 → 중간에 또 죽거나 클릭이 씹혀도 그 화면에 맞는 단계로 돌아감
창 잡기·클릭·키 입력은 image_macro.py 쪽(io)에서 함
"""
import os
import time
from collections import deque

import cv2
import numpy as np

REF_W, REF_H = 1020, 574
FIELD = "중앙 광장"

MAX_DIA = 50              # 한 번 복구에 이보다 많이 들면 안 함
HP_WAIT_MAX = 300         # HP 80% 기다리는 최대 시간(초)
DEATH_N, DEATH_SPAN, REST = 3, 600, 600      # 10분 안에 3번 죽으면 10분 쉼 (1/3 요청: 30분 → 10분)
STONE_EVERY = 1800        # 시간 충전석(5번 키) 간격(초)

# 누르는 자리 (가로 1020 기준)
P_RESTART, P_CROSS, P_SLOT1, P_RECOVER = (510, 453), (750, 26), (200, 152), (95, 504)
P_OK, P_CANCEL, P_CLOSE = (599, 472), (420, 472), (287, 91)
P_NPC, P_AUTO, P_LIST = (859, 156), (840, 444), (162, 300)


class Eye:
    def __init__(self, img_dir):
        self.t = {}
        for f in os.listdir(img_dir):
            if f.startswith("부_") and f.endswith(".png"):
                self.t[f[2:-4]] = cv2.imdecode(np.fromfile(os.path.join(img_dir, f), np.uint8), cv2.IMREAD_GRAYSCALE)
        need = ["사망제목", "재시작", "복구문구", "이동문구", "복구제목", "EXP", "NPC제목", "중앙텔", "안전지대", "중앙광장",
                "NPC버튼", "AUTO", "지불다이아", "무료", "이름1", "이름2", "이름3", "얼굴", "핀"] + [f"숫자{i}" for i in range(10)]
        miss = [n for n in need if self.t.get(n) is None]
        if miss:
            raise RuntimeError("그림 없음: " + ", ".join(miss))

    @staticmethod
    def norm(img):
        """게임 화면(BGR) → 가로 1020으로"""
        h, w = img.shape[:2]
        if w == REF_W:
            return img
        return cv2.resize(img, (REF_W, int(round(h * REF_W / w))),
                          interpolation=cv2.INTER_AREA if w > REF_W else cv2.INTER_CUBIC)

    def locate(self, img):
        """창 그림에서 게임 화면만의 자리 (x, y, 가로, 세로). 위 제목줄·오른쪽 아이콘 줄이 같이 잡혀도 빼고 찾음"""
        h, w = img.shape[:2]
        if w < 300 or h < 170:
            return None
        best = (0, None)
        for top in range(0, 71):                      # 대충 찾고
            best = self._try(img, top, 0, best, 4)
        if best[0] < 1.3:
            return None
        top0, best = best[1][1], (0, None)
        for low in range(0, 11):                      # 아래 테두리까지 따져서 정확한 자리로
            for top in range(max(0, top0 - 8), top0 + 6):
                best = self._try(img, top, low, best, 1)
        return best[1] if best[0] >= 1.4 else None

    def _try(self, img, top, low, best, m):
        """위로 top, 아래로 low 만큼 뺀 자리가 게임 화면이라고 보고 AUTO·지도핀이 제자리(±m)에 있는지"""
        h, w = img.shape[:2]
        gh = h - top - low
        gw = int(round(gh * REF_W / REF_H))
        if gw > w + 2 or w - gw > 130:
            return best
        g = cv2.cvtColor(self.norm(img[top:top + gh, :min(w, gw)]), cv2.COLOR_BGR2GRAY)
        v = self.score(g, "AUTO", (826 - m, 433 - m, 855 + m, 455 + m))[0] + \
            self.score(g, "핀", (981 - m, 186 - m, 998 + m, 209 + m))[0]
        return (v, (0, top, min(w, gw), gh)) if v > best[0] + 0.002 else best

    def who(self, f):
        """이 화면이 Hcsnefs 캐릭터인지: (이름 점수, 얼굴 점수)"""
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        name = max(self.score(g, "이름1", (440, 130, 600, 290))[0], self.score(g, "이름2", (440, 130, 640, 290))[0],
                   self.score(g, "이름3", (440, 165, 580, 210))[0])
        return name, self.score(g, "얼굴", (12, 0, 58, 45))[0]

    def score(self, g, name, box):
        x0, y0, x1, y1 = box
        a = g[max(0, y0):y1, max(0, x0):x1]
        best = (0.0, None)
        for f in (1.0, 0.97, 1.03):
            t = self.t[name]
            if f != 1.0:
                t = cv2.resize(t, None, fx=f, fy=f, interpolation=cv2.INTER_LINEAR)
            if a.shape[0] < t.shape[0] or a.shape[1] < t.shape[1]:
                continue
            _, v, _, p = cv2.minMaxLoc(cv2.matchTemplate(a, t, cv2.TM_CCOEFF_NORMED))
            if v > best[0]:
                best = (float(v), (x0 + p[0] + t.shape[1] // 2, y0 + p[1] + t.shape[0] // 2))
        return best

    def screen(self, f):
        """death / pay / move / recover / npc / town / field / other"""
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        self.g = g
        if self.score(g, "사망제목", (440, 55, 580, 105))[0] >= 0.75 and \
                self.score(g, "재시작", (460, 425, 560, 480))[0] >= 0.75:
            return "death"
        self.free = False
        if self.score(g, "복구문구", (370, 255, 650, 320))[0] >= 0.75:
            return "pay"
        if "무료복구문구" in self.t and self.score(g, "무료복구문구", (360, 250, 660, 320))[0] >= 0.75:
            self.free = True                 # '선택된 경험치를 무료복구 하시겠습니까?' (일일 무료 복구) → 다이아 0
            return "pay"
        if self.score(g, "이동문구", (420, 305, 600, 370))[0] >= 0.75:
            return "move"
        if self.score(g, "복구제목", (45, 65, 140, 115))[0] >= 0.75:
            return "recover"
        if self.score(g, "NPC제목", (28, 65, 155, 115))[0] >= 0.75:
            return "npc"
        return self.zone(g)

    def zone(self, g):
        if self.score(g, "안전지대", (900, 188, 992, 222))[0] >= 0.7:
            return "town"
        if self.score(g, "중앙광장", (912, 172, 992, 206))[0] >= 0.7:
            return "field"
        return "other"

    def cross(self, f):
        """우측 상단 초록 십자가(복구 알림)"""
        a = f[14:46, 734:770].astype(int)
        m = (a[..., 1] > 110) & (a[..., 1] - a[..., 2] > 45) & (a[..., 1] - a[..., 0] > 45)
        return float(m.mean()) >= 0.03

    def slot(self, f):
        """경험치 복구 첫 칸: exp / empty / other"""
        if self.score(self.g, "EXP", (28, 116, 102, 188))[0] >= 0.7:
            return "exp"
        a = f[130:176, 44:86]
        return "empty" if float(a.max(2).mean()) < 25 else "other"

    def recover_ready(self, f):
        """'복구' 버튼이 파랗게 켜졌는지"""
        b, _, r = f[492:516, 128:155].reshape(-1, 3).mean(0)
        return b - r > 22

    def slot_sig(self):
        """첫 칸의 경험치 숫자 부분 (선택돼서 밝아져도 같은 숫자면 같은 걸로 봄)"""
        return self.g[130:148, 105:250].copy()

    def cost(self, f):
        """복구 확인 창의 지불 다이아. 무료=0, 못 읽으면 None"""
        if self.score(self.g, "지불다이아", (340, 372, 460, 415))[0] < 0.75:
            return None
        if self.score(self.g, "무료", (600, 375, 685, 412))[0] >= 0.75:
            return 0
        a = f[384:405, 556:677].max(2)
        n, _, st, _ = cv2.connectedComponentsWithStats((a > 105).astype(np.uint8), connectivity=8)
        gl = sorted(tuple(int(v) for v in st[i][:4]) for i in range(1, n) if 9 <= st[i][3] <= 17 and st[i][2] >= 3)
        s = ""
        for x, y, w, h in gl:
            k = max(1, int(round(w / 7.7)))
            for j in range(k):
                x0, x1 = int(round(x + j * w / k)), int(round(x + (j + 1) * w / k))
                c = a[y:y + h, x0:x1]
                best = (-1.0, "")
                for d in range(10):
                    t = self.t[f"숫자{d}"]
                    if (t.shape[1] <= 5) != (c.shape[1] <= 5):      # 1은 폭이 좁음
                        continue
                    v = float(cv2.matchTemplate(cv2.resize(c, (24, 42)), cv2.resize(t, (24, 42)),
                                                cv2.TM_CCOEFF_NORMED)[0, 0])
                    best = max(best, (v, str(d)))
                if best[0] < 0.6:
                    return None
                s += best[1]
        return int(s) if s else None

    def hp_ok(self, f):
        """HP 바가 80% 넘게 찼는지 (80~83% 자리가 진한 빨강인지)"""
        b, g, r = f[39:45, 217:223].reshape(-1, 3).mean(0)
        return r > 140 and g < 70 and b < 70

    def field_npc(self):
        """NPC 목록에서 '중앙 광장 텔레포터' 자리"""
        v, p = self.score(self.g, "중앙텔", (55, 118, 200, 480))
        return p if v >= 0.85 else None

    def auto(self, f):
        """on / off / None(버튼이 안 보임)"""
        a = f[424:464, 820:860].astype(int)
        b, g, r = a[..., 0], a[..., 1], a[..., 2]
        if float(((r > 170) & (g > 60) & (g < 210) & (b < 120) & (r - b > 90)).mean()) >= 0.05:
            return "on"
        return "off" if self.score(self.g, "AUTO", (815, 420, 868, 468))[0] >= 0.6 else None


class Revive:
    """io: click((x,y)) → bool / scroll((x,y), n) / key5() → bool / log(글) / status(글) / shot(이름)"""

    def __init__(self, eye, io, now=time.time, stone_last=0.0, stone_save=None):
        self.e, self.io, self.now = eye, io, now
        self.stage = "recover"            # recover → heal → travel → hunt
        self.deaths = deque()
        self.rest_until = 0
        self.dia = 0
        self.death_total = 0
        self.stone_last, self.stone_save = stone_last, stone_save
        self.prev, self.since = None, now()
        self.t_click = {}
        self.dead = False
        self.other_said = False
        self.auto_off_t, self.auto_n, self.auto_hold = None, 0, 0
        self._reset_recover()
        self._reset_travel()
        self.heal_t = None
        self.alien_t = None

    # ---- 도우미 ----
    def _reset_recover(self):
        self.r_open = self.r_btn = self.r_paid = self.r_same = self.r_bad = 0
        self.r_end = False
        self.r_sig = None
        self.r_wait = 0
        self.pending = None

    def not_mine(self, f, s, t):
        """창 안의 캐릭터가 Hcsnefs가 아닌 채로 30초 → True (다른 캐릭터로 바꿔 접속한 경우)"""
        if s not in ("town", "field"):
            return False
        n, face = self.e.who(f)
        if face >= 0.6 or n >= 0.8:
            self.alien_t = None
            return False
        self.alien_t = self.alien_t or t
        return t - self.alien_t >= 30

    def _reset_travel(self):
        self.t_try = self.t_scroll = 0
        self.t_wait = 0

    def _click(self, key, p, gap):
        """같은 버튼은 gap초에 한 번만. 눌렀으면 True"""
        if self.now() - self.t_click.get(key, -1e9) < gap:
            return False
        if not self.io.click(p):
            return False
        self.t_click[key] = self.now()
        return True

    def _end_recover(self, why):
        if not self.r_end:
            self.r_end = True
            self.io.log(why)

    # ---- 한 번 보기 ----
    def tick(self, img):
        f = Eye.norm(img)
        if f.shape[0] < 540:
            self.io.status("게임 창 비율이 다름 → 기다림")
            return "other"
        s = self.e.screen(f)
        t = self.now()
        if s not in ("pay", "other") and self.pending is not None:
            self.r_paid += 1
            self.r_btn = 0
            self.dia += self.pending
            self.io.log(f"▶ 경험치 복구 확인 (다이아 {self.pending}개, 시작부터 합계 {self.dia}개)")
            self.pending = None
        if s != self.prev:
            self.prev, self.since = s, t
        if s != "other":
            self.other_said = False
        if s not in ("death", "other"):
            self.dead = False
        if s != "field":
            self.auto_off_t = None
        if self.not_mine(f, s, t):
            self.alien_t = None
            return "alien"
        if self.alien_t is not None:          # 확인될 때까지 아무것도 안 누름
            return s
        getattr(self, "_s_" + s)(f, t, t - self.since)
        return s

    def _s_death(self, f, t, stay):
        if not self.dead:
            self.dead = True
            self.death_total += 1
            self.deaths.append(t)
            self.dead_t = t
            while self.deaths and t - self.deaths[0] > DEATH_SPAN:
                self.deaths.popleft()
            self.io.log(f"💀 죽음 {self.death_total}번째 (최근 10분 {len(self.deaths)}번) → 재시작")
            if len(self.deaths) >= DEATH_N:
                self.rest_until = t + REST
                self.deaths.clear()
                self.io.log(f"😴 10분 안에 {DEATH_N}번 죽음 → 마을에서 {REST // 60}분 쉬었다가 복귀")
            self.stage = "recover"
            self._reset_recover()
            self._reset_travel()
            self.heal_t = None
            self.io.shot("사망")
        self.io.status("💀 죽음 → 재시작 누르는 중")
        if stay >= 1:
            self._click("restart", P_RESTART, 3)

    def _s_pay(self, f, t, stay):
        if stay < 0.6 or t < self.r_wait:
            return
        if self.stage != "recover" or self.r_end:
            self._click("cancel", P_CANCEL, 2)
            return
        c = 0 if getattr(self.e, "free", False) else self.e.cost(f)
        if c is None:
            self.r_bad += 1
            if self.r_bad >= 4 and self._click("cancel", P_CANCEL, 2):
                self.io.shot("복구비용못읽음")
                self._end_recover("⚠ 복구 비용을 못 읽음 → 취소하고 사냥터로 (복구는 72시간 안에 직접)")
            return
        if c > MAX_DIA:
            if self._click("cancel", P_CANCEL, 2):
                self._end_recover(f"⚠ 복구 비용 다이아 {c}개 (한도 {MAX_DIA}개 넘음) → 취소하고 사냥터로")
            return
        if self._click("ok", P_OK, 4):
            self.pending = c              # 창이 닫힌 걸 보고 나서 복구한 것으로 셈
            self.r_wait = t + 4

    def _s_recover(self, f, t, stay):
        if self.stage != "recover" or self.r_end:
            self._click("close", P_CLOSE, 2)
            return
        self.io.status("✚ 경험치 복구 중")
        if stay < 1 or t < self.r_wait:
            return
        k = self.e.slot(f)
        if k == "empty":
            self._end_recover("✅ 경험치 복구 완료 (목록 비었음)" if self.r_paid else "복구할 경험치 없음 (목록 비었음)")
        elif k == "other":
            if stay >= 8:
                self._end_recover("⚠ 복구 목록 첫 칸이 경험치가 아님 → 건드리지 않고 넘어감")
        else:
            if self.r_paid:                     # 확인을 누른 뒤에도 남아 있음: 다음 건인지, 안 줄어든 건지
                sig = self.e.slot_sig()
                if self.r_sig is not None and self.r_sig[0] != self.r_paid:
                    same = float(cv2.matchTemplate(sig, self.r_sig[1], cv2.TM_CCOEFF_NORMED)[0, 0]) >= 0.93
                    self.r_same = self.r_same + 1 if same else 0
                    self.r_sig = None
                if self.r_same >= 3 or self.r_paid >= 16:
                    self.io.shot("복구안줄어듦")
                    self._end_recover("⚠ 복구를 눌러도 목록이 안 줄어듦 → 그만하고 사냥터로")
                    return
            if self.r_btn >= 6:
                self.io.shot("복구창안뜸")
                self._end_recover("⚠ 복구를 눌러도 확인 창이 안 뜸 → 넘어감")
            elif self.e.recover_ready(f):
                self.r_sig = (self.r_paid, self.e.slot_sig())
                if self._click("recover", P_RECOVER, 2.5):
                    self.r_btn += 1
            elif stay >= 40:
                self._end_recover("⚠ 경험치 항목이 선택되지 않음 → 넘어감")
            else:
                self._click("slot", P_SLOT1, 2.5)

    def _s_npc(self, f, t, stay):
        if self.stage != "travel":
            self._click("close", P_CLOSE, 2)
            return
        if stay < 0.8 or t < self.t_wait:
            return
        p = self.e.field_npc()
        if p:
            if self._click("tele", p, 6):
                self.io.log(f"▶ {FIELD} 텔레포터")
                self.t_try += 1
                self.t_wait = t + 6
        elif self.t_scroll < 8:
            self.t_scroll += 1
            self.io.scroll(P_LIST, -3)
            self.t_wait = t + 1.2
        elif self._click("close", P_CLOSE, 2):
            self.io.shot("텔레포터없음")
            self.io.log(f"⚠ NPC 목록에 '{FIELD} 텔레포터'가 없음 → 1분 뒤 다시")
            self.t_scroll = 0
            self.t_wait = t + 60

    def _s_move(self, f, t, stay):
        if stay < 0.6:
            return
        if self.stage != "travel":
            self._click("cancel", P_CANCEL, 2)
        elif self._click("ok", P_OK, 4):
            self.io.log("▶ 이동 확인")
            self.t_wait = t + 15

    def _s_town(self, f, t, stay):
        if self.stage == "hunt":
            if stay < 10:
                return
            self.io.log("마을로 돌아와 있음 → 다시 사냥터로")
            self.stage = "recover"
            self._reset_recover()
            self._reset_travel()
            self.heal_t = None
        if self.stage == "recover":
            if stay < 3 or t < self.r_wait:
                return
            if self.r_end:
                if self.e.cross(f):
                    self.io.log("ℹ 복구 알림이 아직 떠 있음 (못 한 경험치나 아이템 복구가 남음 — 72시간 안에 직접 확인)")
                self.stage = "heal"
            elif self.e.cross(f):
                if self.r_open >= 4:
                    self.io.shot("복구창안열림")
                    self._end_recover("⚠ 복구 알림을 눌러도 창이 안 열림 → 넘어감")
                elif self._click("cross", P_CROSS, 4):
                    self.r_open += 1
                    self.io.log("▶ 복구 알림(초록 십자가)")
            elif stay >= 5:
                self._end_recover("복구 알림 없음 → 복구할 것 없음")
            return
        if self.stage == "heal":
            self.heal_t = self.heal_t or t
            if t < self.rest_until:
                m = int(self.rest_until - t)
                self.io.status(f"😴 마을에서 쉬는 중 (남은 시간 {m // 60}분 {m % 60}초)")
                return
            ok = self.e.hp_ok(f)
            if not ok and t - self.heal_t < HP_WAIT_MAX:
                self.io.status("❤ HP 80% 찰 때까지 마을에서 기다리는 중")
                return
            self.io.log("❤ HP 80% 이상 → 출발" if ok else f"⚠ HP가 {HP_WAIT_MAX // 60}분 동안 80%가 안 됨 → 그냥 출발")
            self.stage = "travel"
            self._reset_travel()
        self.io.status(f"🚶 {FIELD}(으)로 이동 중")
        if t < self.t_wait:
            return
        if self.t_try >= 5:
            self.io.shot("이동실패")
            self.io.log("⚠ 이동을 5번 못 함 → 1분 뒤 다시")
            self._reset_travel()
            self.t_wait = t + 60
            return
        if self._click("npc", P_NPC, 5):
            self.t_scroll = 0
            self.io.log("▶ NPC 버튼")

    def _s_field(self, f, t, stay):
        if self.stage != "hunt":
            if stay < 1.5:
                return
            self.io.log(f"✅ {FIELD} 도착")
            self.stage = "hunt"
            self.auto_n = self.auto_hold = 0
        a = self.e.auto(f)
        if a == "on":
            if self.auto_n:
                self.io.log("✅ AUTO 켜짐 → 사냥 중")
            self.auto_off_t, self.auto_n = None, 0
            left = STONE_EVERY - (t - self.stone_last)
            if left <= 0 and self.io.key5():
                self.stone_last, left = t, STONE_EVERY
                if self.stone_save:
                    self.stone_save(t)
                self.io.log(f"💎 시간 충전석 ({getattr(self, 'STONE_KEY', '5번')} 키) → 30분 뒤 다시")
            self.io.status(f"⚔ {FIELD} 사냥 중 · 죽음 {self.death_total}번 · 다이아 {self.dia}개 · 충전석 {max(0, int(left)) // 60}분 뒤 (F8 정지)")
        elif a == "off":
            self.auto_off_t = self.auto_off_t or t
            if t < self.auto_hold or t - self.auto_off_t < 6:        # 켜진 AUTO 불빛이 깜빡여 꺼진 것처럼 보일 때가 있음 → 6초 내내 꺼져 보여야 누름 (켜진 걸 다시 눌러 끄는 것 방지)
                return
            # 누르기 전에 1.5초 동안 4번 더 봄: 켜진 AUTO 불빛은 깜빡여서 꺼진 순간만 찍힐 수 있음 → 한 번이라도 켜져 보이면 안 누름 (켜진 걸 눌러 끄는 것 방지)
            grab = getattr(self.io, "grab", None)
            if grab:
                for _ in range(4):
                    time.sleep(0.35)
                    try:
                        im = grab()
                    except Exception:
                        im = None
                    if im is not None and self.e.auto(Eye.norm(im)) == "on":
                        self.auto_off_t = None
                        return
            if self.auto_n >= 5:
                self.io.log("⚠ AUTO를 5번 눌러도 안 켜짐 → 1분 뒤 다시")
                self.io.shot("AUTO안켜짐")
                self.auto_n, self.auto_hold = 0, t + 60
            elif self._click("auto", P_AUTO, 4):
                self.auto_n += 1
                self.auto_off_t = None
                self.auto_hold = t + 8                              # 누른 뒤 8초는 켜지는 걸 기다림
                self.io.log("▶ AUTO 꺼져 있음 → 누름")

    def _s_other(self, f, t, stay):
        """로딩 중이거나 모르는 화면: 아무것도 안 누름"""
        if stay >= 180 and not self.other_said:
            self.other_said = True
            self.io.shot("모르는화면")
            self.io.log("⚠ 3분째 모르는 화면 (다른 지역·점검·다른 창) → 누르지 않고 기다림 (화면은 막힘기록에 저장)")
        if stay >= 5:
            self.io.status("모르는 화면 → 기다리는 중")


# ===================== 🗼 지배의 탑 (본케 '악몽') =====================
# 죽음 → 재시작 → 경험치 복구(초록 십자가) → (물약 모자라면 잡화상인에서 1000개) → NPC → '지배의 탑 정상 포탈 C'
# → 이동 확인 → 지배의 탑 정상 → 오른쪽 위로 걸어감(맞으면 바로 AUTO) → AUTO
P_JOY = (153, 453)          # 조이스틱 가운데 (가로 1020 기준)
P_POTION = (262, 44, 300, 62)     # 물약 개수 숫자 칸


TOWER_LIMIT = {"npc": 45, "move": 30, "shop": 90, "recover": 90, "pay": 45, "other": 120}   # 이 화면에서 이 초 넘게 그대로면 ESC


TOWER_WP = [(617, 418), (504, 429), (423, 413), (381, 373), (398, 338), (422, 300)]   # 끝점 = 사냥 자리 (사용자 지정, 03:18)
P_MINI, P_MAPX = (938, 128), (981, 35)     # 미니맵(누르면 지도) · 지도 X


class TowerEye(Eye):
    def __init__(self, img_dir):
        super().__init__(img_dir)
        rd = lambda n, fl: cv2.imdecode(np.fromfile(os.path.join(img_dir, n), np.uint8), fl)
        self.map_ref = rd("탑_지도.png", cv2.IMREAD_GRAYSCALE)        # 사람이 그려 준 길이 있는 지도 (원래 크기 1388 기준)
        self.map_arrow = rd("탑_화살표.png", cv2.IMREAD_GRAYSCALE)
        self.map_title = rd("탑_지도제목.png", cv2.IMREAD_GRAYSCALE)
        big = rd("탑_화살표큰.png", cv2.IMREAD_GRAYSCALE)        # 내 화살표는 보는 방향대로 돌아감 → 20도씩 돌린 그림 18개
        h, w = big.shape
        self.map_arrows = []
        for a in range(0, 360, 20):
            m = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1.0)
            self.map_arrows.append(cv2.warpAffine(big, m, (w, h), borderValue=0)[8:-8, 8:-8])

    def _map_gray(self, f):
        n = cv2.cvtColor(cv2.resize(f, (1388, 781), interpolation=cv2.INTER_LINEAR), cv2.COLOR_BGR2GRAY)
        ok = float(cv2.minMaxLoc(cv2.matchTemplate(n[10:90, 1050:1300], self.map_title, cv2.TM_CCOEFF_NORMED))[1]) >= 0.75
        return n, ok

    def _wp_patch(self, k):
        if not hasattr(self, "_wpp"):
            self._wpp = {}
        if k not in self._wpp:
            x, y = TOWER_WP[k]
            h, w = self.map_ref.shape
            self._wpp[k] = self.map_ref[max(0, y - 55):min(h, y + 55), max(0, x - 70):min(w, x + 70)], \
                (x - max(0, x - 70), y - max(0, y - 55))
        return self._wpp[k]

    def map_view(self, f):
        """지도 화면 → (내 화살표 자리, {경유점 번호: (화면 자리, 점수)}) · 지도가 아니면 None
        지도는 늘 내 위치를 가운데로 보여 줌 → 경유점 주변 그림을 지금 지도에서 찾아 '내 위치 → 경유점' 방향을 냄"""
        n, ok = self._map_gray(f)
        if not ok:
            return None
        area = n[140:680, 0:1280]
        best = (0.0, (694, 405))
        for r in self.map_arrows:
            _, va, _, pa = cv2.minMaxLoc(cv2.matchTemplate(area, r, cv2.TM_CCOEFF_NORMED))
            if va > best[0]:
                best = (va, (pa[0] + r.shape[1] // 2, 140 + pa[1] + r.shape[0] // 2))
        me = best[1] if best[0] >= 0.6 else (694, 405)        # 못 찾으면 지도 가운데(지도는 보통 나를 가운데로)
        found = {}
        for k in range(len(TOWER_WP)):
            pt, (ox, oy) = self._wp_patch(k)
            if pt.shape[0] > area.shape[0] or pt.shape[1] > area.shape[1]:
                continue
            _, v, _, p = cv2.minMaxLoc(cv2.matchTemplate(area, pt, cv2.TM_CCOEFF_NORMED))
            found[k] = ((p[0] + ox, 140 + p[1] + oy), float(v))
        return me, found

    def map_dbg(self, f):
        n, ok = self._map_gray(f)
        return f"지도화면 {'예' if ok else '아니오'}"

    def zone(self, g):
        # '지배의 탑 입구'와 '지배의 탑 정상' 글자가 거의 같아서 둘 다 재보고 더 맞는 쪽으로 (먼저 맞는 쪽 X)
        a = self.score(g, "탑입구", (870, 168, 1005, 210))[0]
        b = self.score(g, "탑정상", (870, 168, 1005, 210))[0]
        if max(a, b) < 0.75:
            return "other"
        return "town" if a > b else "field"

    def screen(self, f):
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        self.g = g
        if self.score(g, "상점제목", (800, 10, 920, 60))[0] >= 0.8:
            return "shop"
        if "종료문구" in self.t and self.score(g, "종료문구", (380, 350, 650, 420))[0] >= 0.8:
            return "quit"            # ESC 때문에 뜬 '게임을 종료 하시겠습니까?' → 취소
        return super().screen(f)

    def who(self, f):
        return 1.0, 1.0            # 창 제목(악몽)으로 이미 고른 창

    def field_npc(self):
        v, p = self.score(self.g, "포탈C", (120, 110, 320, 480))
        return p if v >= 0.93 else None

    def shop_npc(self):
        v, p = self.score(self.g, "잡화상인", (40, 110, 200, 480))
        return p if v >= 0.85 else None

    def potion_low(self, f):
        """물약 개수가 한 자리 수(10개 미만)인지 — 숫자 칸의 글자 폭으로 봄"""
        x0, y0, x1, y1 = P_POTION
        a = f[y0:y1, x0:x1].astype(int)
        b_, g_, r_ = a[..., 0], a[..., 1], a[..., 2]
        org = (r_ > 150) & (g_ > 90) & (g_ < 215) & (b_ < 110) & (r_ - b_ > 80)      # 주황 글자만 (흰 물약 그림은 뺌)
        cols = np.where(org.sum(0) >= 2)[0]
        if len(cols) == 0:
            return False           # 숫자가 안 보임(공지 글자에 가려짐 등) → 모름 = 안 삼
        return int(cols[-1] - cols[0]) <= 7


class TowerRevive(Revive):
    STONE_KEY = "Q"
    """io 에 walk((dx,dy), 초) · drag(시작, 끝) 이 더 있어야 함"""

    def __init__(self, eye, io, now=time.time):
        super().__init__(eye, io, now=now, stone_last=0.0)      # 시간 충전석(Q): AUTO 켜지면 바로 한 번, 그 뒤 30분마다
        self.buy = "no"            # no → need → npc → shop → done
        self.walk_n = 0
        self.walk_hp = True
        self.to_key, self.to_n = None, 0      # 시간초과: 어떤 화면 몇 번째
        self.reset_req = False                # True → 바깥에서 처음부터 다시
        self.r_retry = 0                      # 경험치 복구 다시 한 횟수 (복구는 꼭 해야 함)
        self.npc_miss = 0                     # NPC 버튼 눌렀는데 목록이 안 열린 횟수
        self.npc_esc = 0                      # 그래서 ESC 누른 횟수

    def not_mine(self, f, s, t):
        return False

    DEST, TELE = "지배의 탑 정상", "지배의 탑 정상 포탈 C"     # 사냥터 이름 · NPC 목록에서 누를 칸 (기록용)

    def _s_quit(self, f, t, stay):
        """'게임을 종료 하시겠습니까?' → 절대 확인 X, 취소"""
        if stay >= 0.5 and self._click("quitno", (420, 471), 2):
            self.io.log("▶ '게임을 종료 하시겠습니까?' → 취소 (끄지 않음)")

    # ---- 경험치 복구는 꼭: 중간에 안 되면 '넘어가지' 않고 창 닫고 처음(복구 알림)부터 다시 ----
    TOWER_MAX_DIA = 10 ** 9   # 다이아 한도 없음 — 얼마가 들든 무조건 복구 (1/1 요청: 다이아 넘쳐서 계속 복구)

    def _reset_recover(self):
        super()._reset_recover()
        self.r_blind = False      # 복구 알림이 안 보여도 한 번은 눌러 봄

    def _end_recover(self, why):
        if self.r_end:
            return
        done = why.startswith("✅") or "목록 비었음" in why
        give_up = ("첫 칸이 경험치가 아님" in why or "한도" in why or "복구 알림 없음" in why)
        if done or give_up:
            if done:
                self.r_retry = 0
            return super()._end_recover(why)
        self.r_retry += 1
        wait = min(60, 5 * self.r_retry)
        self.io.log(f"{why.replace('→ 넘어감', '').replace('→ 그만하고 사냥터로', '').strip()} "
                    f"→ 복구는 꼭 해야 해서 창 닫고 {wait}초 뒤 복구 알림부터 다시 ({self.r_retry}번째)")
        self.io.shot("복구다시")
        if self.prev == "pay":
            self.io.click(P_CANCEL)
        elif self.prev == "recover":
            self.io.click(P_CLOSE)
        self._reset_recover()
        self.stage = "recover"
        self.r_wait = self.now() + wait

    def _s_pay(self, f, t, stay):
        if stay < 0.6 or t < self.r_wait:
            return
        if self.stage != "recover" or self.r_end:
            self._click("cancel", P_CANCEL, 2)
            return
        c = 0 if getattr(self.e, "free", False) else self.e.cost(f)
        if c is None:
            self.r_bad += 1
            if self.r_bad < 4:
                return
            if self.r_bad == 4:
                self.io.shot("복구비용못읽음")
                self.io.log("⚠ 복구 비용 숫자를 못 읽음 → 그래도 확인 누름 (복구는 꼭)")
        elif c > self.TOWER_MAX_DIA:
            if self._click("cancel", P_CANCEL, 2):
                self._end_recover(f"⚠ 복구 비용 다이아 {c}개 (한도 {self.TOWER_MAX_DIA}개 넘음) → 취소 · 직접 확인 필요")
            return
        if self._click("ok", P_OK, 4):
            self.pending = c or 0         # 창이 닫힌 걸 보고 나서 복구한 것으로 셈
            self.r_wait = t + 4

    def tick(self, img):
        s = super().tick(img)
        lim = TOWER_LIMIT.get(s)
        if not lim or s != self.prev:
            return s
        t = self.now()
        stay = t - self.since
        key = (s, round(self.since, 1))
        if key != self.to_key:
            self.to_key, self.to_n = key, 0
        if stay >= lim * (self.to_n + 1):
            if s == "other":
                # 정해진 사냥터가 아닌 곳(직접 옮겨 둔 곳)에서 AUTO 사냥 중이면 ESC 누르지 않고 그대로 둠
                try:
                    f = Eye.norm(img)
                    if self.e.auto(f) == "on":
                        self.since = t
                        self.io.status("🗺 정해진 사냥터가 아닌 곳에서 AUTO 사냥 중 → 그대로 둠")
                        return s
                    # 정해진 곳은 아니지만 사냥터(Normal Zone)인데 AUTO만 꺼짐 → ESC 대신 AUTO 켜기 (예: 던전 시간 끝나 옮겨 둔 부케)
                    self.e.f = f
                    if hasattr(self.e, "_safe_blue") and not self.e._safe_blue() and self.e.auto(f) == "off":
                        self.since = t
                        self.io.click(P_AUTO)
                        self.io.log("▶ 정해진 사냥터는 아니지만 사냥터에서 AUTO가 꺼져 있음 → AUTO 누름 (ESC 안 누름)")
                        return s
                except Exception:
                    pass
            self.to_n += 1
            self.io.shot_img(f"시간초과_{s}", img)
            if self.to_n >= 3:
                self.io.log(f"⏱ '{s}' 화면 {int(stay)}초째 그대로 · ESC 3번 해도 안 바뀜 → 처음부터 다시")
                self.reset_req = True
            else:
                self.io.log(f"⏱ '{s}' 화면 {int(stay)}초째 그대로 → ESC ({self.to_n}번째, 화면은 막힘기록에 저장)")
            self.io.esc()
        return s

    def _s_town(self, f, t, stay):
        # NPC 버튼을 4번 눌러도 NPC 목록이 안 열림 → 뭔가 덮고 있음: 사진 저장 · ESC → 3번째면 처음부터 다시
        if self.stage == "travel" and self.npc_miss >= 4 and t >= self.t_wait:
            self.npc_miss = 0
            self.npc_esc += 1
            self.io.shot("NPC목록안열림")
            if self.npc_esc >= 3:
                self.npc_esc = 0
                self.io.log("⚠ NPC 버튼을 눌러도 목록이 계속 안 열림 (ESC 2번 해도 그대로) → 처음부터 다시")
                self.reset_req = True
                return
            self.io.log(f"⚠ NPC 버튼을 4번 눌러도 NPC 목록이 안 열림 → ESC로 덮은 창 닫고 다시 ({self.npc_esc}번째, 화면은 막힘기록에 저장)")
            self.io.esc()
            self.t_wait = t + 3
            return
        # 샀다고 했는데 물약 칸이 아직 10개 아래 → 실제로 못 산 것 → 출발 전에 확인하고 2번까지 다시 사기
        if self.stage == "heal" and self.buy == "done" and not getattr(self, "buy_ok", False):
            if stay < 1.5:
                return
            n = getattr(self, "buy_retry", 0)
            if self.e.potion_low(f) and n < 2:
                self.buy_retry = n + 1
                self.buy = "need"
                self.io.shot("물약못삼")
                self.io.log(f"⚠ 물약을 샀는데 물약 칸이 아직 10개 아래 → 다시 사기 ({n + 1}번째, 화면은 막힘기록에 저장)")
            else:
                self.buy_ok = True
                if self.e.potion_low(f):
                    self.io.log("⚠ 물약을 3번 사도 물약 칸이 10개 아래 → 그냥 출발 (상점 화면은 막힘기록에 저장)")
        before = self.t_click.get("npc")
        self._s_town_body(f, t, stay)
        if self.stage == "travel" and self.t_click.get("npc") != before:
            self.npc_miss += 1

    def _s_town_body(self, f, t, stay):
        if self.stage == "heal" and self.buy == "no" and self.e.potion_low(f):
            self.buy = "need"
            self.io.log("🧪 물약이 10개 아래 → 잡화상인에서 1000개 사기")
        if self.stage == "heal" and self.buy in ("need", "npc"):
            if t < self.t_wait:
                return
            if self._click("npc", P_NPC, 5):
                self.buy = "npc"
                self.t_wait = t + 2
            return
        if self.stage == "heal" and self.buy == "shop":
            # 잡화상인 앞으로 순간이동한 뒤: 화면의 '[잡화상인]' 글자 아래(사람)를 눌러 상점 열기
            if t < self.t_wait:
                return
            v, p = self.e.score(self.e.g, "잡화라벨", (0, 60, 1020, 520))
            if v >= 0.8:
                if self._click("shopper", (p[0], p[1] + 40), 4):
                    self.io.log("▶ 잡화상인 누름 → 상점")
                    self.t_wait = t + 3
                return
            if stay >= 15:
                self.io.log("⚠ 잡화상인이 화면에 안 보임 → 물약은 건너뜀")
                self.buy = "done"
            return
        if self.stage == "recover":
            self.walk_n = 0
            # 복구 알림(초록 십자가)을 못 알아봤을 수도 있음 → '알림 없음'으로 넘어가기 전에 그 자리를 한 번은 눌러 봄
            if (not self.r_end and not self.r_blind and stay >= 4 and t >= self.r_wait
                    and not self.e.cross(f)):
                self.r_blind = True
                if self._click("cross", P_CROSS, 4):
                    self.io.log("▶ 복구 알림이 안 보이지만 혹시 몰라 그 자리 한 번 눌러 봄")
                    self.r_wait = t + 3
                return
        super()._s_town(f, t, stay)

    def _s_npc(self, f, t, stay):
        self.npc_miss = self.npc_esc = 0      # NPC 목록 열림 → 정상
        if self.buy in ("need", "npc") and self.stage == "heal":
            if stay < 0.8 or t < self.t_wait:
                return
            p = self.e.shop_npc()
            if p and self._click("shopnpc", p, 6):
                self.io.log("▶ NPC 즉시 이동 → 잡화상인")
                self.buy = "shop"
                self.t_wait = t + 4
            elif not p:
                self.io.drag((P_LIST[0], 300), (P_LIST[0], 420))    # 위로 올려서 다시
                self.t_wait = t + 1.2
            return
        if self.stage != "travel":
            self._click("close", P_CLOSE, 2)
            return
        if stay < 0.8 or t < self.t_wait:
            return
        p = self.e.field_npc()
        if p:
            if self._click("tele", p, 6):
                self.io.log(f"▶ {self.TELE}")
                self.t_try += 1
                self.t_wait = t + 6
        elif self.t_scroll < 6:
            self.t_scroll += 1
            self.io.drag((P_LIST[0], 440), (P_LIST[0], 220))       # 목록은 휠이 아니라 끌어서 내림
            self.t_wait = t + 1.2
        elif self._click("close", P_CLOSE, 2):
            self.io.shot("포탈C없음")
            self.io.log(f"⚠ NPC 목록에 '{self.TELE}'가 없음 → 1분 뒤 다시")
            self.t_scroll = 0
            self.t_wait = t + 60

    def _s_shop(self, f, t, stay):
        if self.buy != "shop":
            self._click("close", (982, 34), 2)
            return
        if stay < 1 or t < self.t_wait:
            return
        g = self.e.g
        v, p = self.e.score(g, "강력물약", (60, 130, 320, 440))
        if v < 0.8:
            self.io.log("⚠ 상점에 강력 체력 회복제가 안 보임 → 닫음")
            self.buy = "done"
            self._click("close", (982, 34), 2)
            return
        self.io.click(p)
        time.sleep(0.8)
        v2, q = self.e.score(g, "천개", (300, 480, 560, 540))
        self.io.click(q if v2 >= 0.75 else (505, 516))
        time.sleep(0.8)
        self.io.click((911, 516))            # 모두 구매
        time.sleep(1.5)
        # '구매 하겠습니까?' 확인 창 → 확인 (잊혀진 섬 잡화상인은 이 창이 뜸 · 안 누르면 못 삼)
        for _ in range(3):
            try:
                im = self.io.grab()
            except Exception:
                im = None
            if im is None:
                break
            gi = cv2.cvtColor(Eye.norm(im), cv2.COLOR_BGR2GRAY)
            if "구매문구" in self.e.t and self.e.score(gi, "구매문구", (380, 340, 660, 420))[0] >= 0.8:
                self.io.click((599, 471))
                self.io.log("▶ '구매 하겠습니까?' → 확인")
                time.sleep(1.5)
                continue
            self.io.shot_img("상점_구매누른뒤", im)      # 실제로 샀는지 확인용 (지금 화면)
            break
        self.io.log("✅ 강력 체력 회복제 1000개 구매")
        self.buy = "done"
        self._click("close", (982, 34), 2)
        self.t_wait = t + 2

    def _s_field(self, f, t, stay):
        if self.stage != "hunt":
            if stay < 1.5:
                return
            if t - getattr(self, "dead_t", -1e9) < 30:
                # 죽고 '재시작' 누른 직후엔 잠깐 사냥터 화면이 그대로 보임 → 도착으로 착각하지 않고 마을로 옮겨질 때까지 기다림
                self.io.status("💀 재시작 → 마을로 옮겨지는 중")
                return
            self.io.log(f"✅ {self.DEST} 도착 → 그 자리에서 AUTO (걸어가지 않음)")
            self.stage = "hunt"
            self.buy = "no"
            self.buy_retry = 0
            self.buy_ok = False
            self.walk_n = 99          # 사냥 자리로 걷기 안 함 (포탈 C 도착한 자리에서 바로 AUTO)
            self.wp_i = -1
            self.last_pt = None
            self.auto_n = self.auto_hold = 0
        if self.walk_n < 60:
            if not self.e.hp_ok(f) or self.e.auto(f) == "on":
                self.io.log("⚔ 걸어가다 맞음(HP 80% 아래) → 걷기 멈추고 AUTO")
                self.walk_n = 99
            else:
                self._walk_step()
                return
        super()._s_field(f, t, stay)

    def _walk_step(self):
        """지도 열기 → 경유점 그림 찾기 → 지도 닫기 → 다음 경유점 쪽으로 1.2초 (막히면 옆으로)"""
        self.walk_n += 1
        self.io.click(P_MINI)
        time.sleep(1.2)
        img = self.io.grab()
        mv = self.e.map_view(Eye.norm(img)) if img is not None else None
        self.io.click(P_MAPX)
        time.sleep(0.7)
        wp = TOWER_WP
        good = {k: v for k, v in (mv[1].items() if mv else []) if v[1] >= 0.72}
        if not mv or not good:
            if img is not None:
                self.io.log("   (지도에서 길을 못 찾음: " + (self.e.map_dbg(Eye.norm(img)) if not mv else
                            f"경유점 최고 점수 {max(v[1] for v in mv[1].values()):.2f}") + ")")
                self.io.shot_img("지도못찾음", img)
            self.walk_fail = getattr(self, "walk_fail", 0) + 1
            if self.walk_fail >= 5:
                self.io.log("⚠ 지도에서 길을 5번 못 찾음 → 그 자리에서 AUTO")
                self.walk_n = 99
            return
        self.walk_fail = 0
        me = mv[0]
        i = getattr(self, "wp_i", -1)
        if i < 0 or i not in good:
            # 지금 지도에 보이는 경유점 중 나와 가장 가까운 것부터 (지난번보다 뒤로 가진 않음)
            cand = [k for k in good if k >= max(0, i)] or list(good)
            i = min(cand, key=lambda k: (good[k][0][0] - me[0]) ** 2 + (good[k][0][1] - me[1]) ** 2)
        while True:
            p = good[i][0]
            d2 = (p[0] - me[0]) ** 2 + (p[1] - me[1]) ** 2
            if d2 < 40 ** 2 and i < len(wp) - 1 and (i + 1) in good:
                i += 1
                continue
            break
        self.wp_i = i
        p = good[i][0]
        dx, dy = p[0] - me[0], p[1] - me[1]
        if i == len(wp) - 1 and dx * dx + dy * dy < 45 ** 2:
            self.io.log("📍 사냥 자리 도착 → AUTO")
            self.walk_n = 99
            return
        lp = getattr(self, "last_pt", None)
        self.last_pt = (i, p)
        moved = not (lp and lp[0] == i and (lp[1][0] - p[0]) ** 2 + (lp[1][1] - p[1]) ** 2 < 6 ** 2)
        if not moved:          # 경유점이 지도에서 제자리 = 나도 안 움직임 = 막힘 → 옆으로
            self.stuck_n = getattr(self, "stuck_n", 0) + 1
            sgn = 1 if self.stuck_n % 2 else -1
            dx, dy = -dy * sgn, dx * sgn
        else:
            self.stuck_n = 0
        self.io.log(f"   🚶 경유점 {i + 1}/{len(wp)} 이 지도에서 ({dx:+d}, {dy:+d}) 쪽 (점수 {good[i][1]:.2f})"
                    + (" (막힘 → 옆으로)" if self.stuck_n else ""))
        self.io.walk((dx, dy), 1.2)


# ===================== 🏝 잊혀진 섬 동쪽 지역 (본케 '악몽') =====================
# 죽으면 '잊혀진 섬 대기 마을'에서 깨어남 (NPC 목록: 기란 텔레포터 · 잊혀진 섬 텔레포터 · 회복의 신녀 — 잡화상인 없음)
# 죽음 → 재시작 → 경험치 복구(꼭) → [대기 마을] NPC → '잊혀진 섬 텔레포터' → 확인
# → [잊혀진 섬 마을] (물약 모자라면 여기서 잡화상인 1000개) → NPC → '동쪽 지역 텔레포터' → 확인 → 도착(Normal Zone) → AUTO
class IsleEye(TowerEye):
    isle = True          # 마지막으로 본 마을이 잊혀진 섬인지

    def zone(self, g):
        safe = self._safe_blue() or max(self.score(g, "안전지대", (900, 188, 992, 232))[0],
                   self.score(g, "잊섬안전", (900, 188, 992, 232))[0] if "잊섬안전" in self.t else 0.0) >= 0.7
        here = self.score(g, "잊혀진섬", (870, 160, 1005, 225))[0] >= 0.58     # 글자 뒤 배경·창 크기 따라 0.62~1.0 (탑 화면은 0.4 아래)
        if here:
            if safe and self.score(g, "대기마을", (870, 160, 1010, 225))[0] >= 0.6:     # 대기 마을 0.87 · 다른 곳 0.3 아래
                self.isle = False             # 잊혀진 섬 '대기 마을' (죽으면 여기) → 잊혀진 섬 텔레포터부터
                return "town"
            self.isle = True
            return "town" if safe else "field"
        if TowerEye.zone(self, g) == "town":     # 지배의 탑 입구 마을에서 깨어남
            self.isle = False
            return "town"
        return "other"

    def screen(self, f):
        self.f = f
        return super().screen(f)

    def _safe_blue(self):
        """지역 이름 밑 'Safety Zone'은 파란 글자, 'Normal Zone'은 흰 글자 → 색으로 마을/사냥터 구분"""
        f = getattr(self, "f", None)
        if f is None:
            return False
        a = f[194:214, 905:990].astype(int)
        b, gg, r = a[..., 0], a[..., 1], a[..., 2]
        blue = float(((b > 150) & (b - r > 80) & (b - gg > 30)).mean())
        white = float(((b > 180) & (gg > 180) & (r > 180)).mean())
        return blue >= 0.04 and white < 0.035

    def field_npc(self):
        if self.isle:
            v, p = self.score(self.g, "잊섬동쪽텔", (20, 110, 320, 480))
            return p if v >= 0.9 else None          # 동쪽 0.93~1.0 · 남쪽/북쪽 칸 0.85 아래
        if "잊섬텔" in self.t:
            v, p = self.score(self.g, "잊섬텔", (20, 110, 320, 480))
            return p if v >= 0.93 else None
        return None


class MenuCloseMixin:
    """≡ 메뉴판이 열려 있으면(ESC로 열림 등) 지역 이름이 가려져 '모르는 화면'이 됨 → 메뉴판 X 누르고 넘어감"""
    def tick(self, img):
        try:
            f = Eye.norm(img)
            g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
            if "메뉴판" in self.e.t and self.e.score(g, "메뉴판", (760, 260, 1020, 350))[0] >= 0.75:     # 작은 창에선 0.84~0.87
                t = self.now()
                if t - getattr(self, "_menu_t", 0) >= 2:
                    self._menu_t = t
                    self.io.click((988, 28))
                    self.io.log("▶ ≡ 메뉴판이 열려 있음 → 닫기")
                return "menu"
        except Exception:
            pass
        return super().tick(img)


class IsleRevive(MenuCloseMixin, TowerRevive):
    DEST, TELE = "잊혀진 섬 동쪽 지역", "동쪽 지역 텔레포터"

    def _s_npc(self, f, t, stay):
        self.TELE = "동쪽 지역 텔레포터" if self.e.isle else "잊혀진 섬 텔레포터"
        # 물약 사러 NPC 목록을 열었는데 8초 동안 잡화상인이 없음 (대기 마을 등) → 여기선 안 사고 잊혀진 섬 마을 가서 삼
        if self.stage == "heal" and self.buy in ("need", "npc") and stay >= 8 and not self.e.shop_npc():
            self.buy = "later"
            self.io.log("🧪 이 마을 NPC 목록엔 잡화상인이 없음 → 물약은 잊혀진 섬 마을에 가서 1000개 사기")
            self._click("close", P_CLOSE, 2)
            return
        super()._s_npc(f, t, stay)

    def _s_town(self, f, t, stay):
        # 잊혀진 섬이 아닌 마을 + '잊혀진 섬 텔레포터' 그림이 아직 없음 → 누르지 않고 알림 (1분마다 다시 봄)
        # 대기 마을엔 잡화상인이 없음 → 물약은 잊혀진 섬 마을에 가서 삼
        if self.stage == "heal" and not self.e.isle and self.buy == "no" and self.e.potion_low(f):
            self.buy = "later"
            self.io.log("🧪 물약이 10개 아래 → 대기 마을엔 잡화상인이 없어서 잊혀진 섬 마을에 가서 1000개 사기")
        if self.stage == "travel" and self.e.isle and self.buy == "later":
            self.buy = "need"
            self.stage, self.heal_t = "heal", t - HP_WAIT_MAX      # HP는 대기 마을에서 이미 5분 기다렸음 → 사고 바로 출발
            self.io.log("🧪 잊혀진 섬 마을 도착 → 잡화상인에서 물약 1000개 사기")
            return
        if self.stage == "travel" and not self.e.isle and "잊섬텔" not in self.e.t:
            if t >= self.t_wait:
                self.io.shot("잊섬아닌마을")
                self.io.log("⚠ 잊혀진 섬이 아닌 마을에서 깨어남 · '잊혀진 섬 텔레포터' 그림이 아직 없음 → 직접 잊혀진 섬으로 옮겨 주세요 (1분마다 다시 봄)")
                self.t_wait = t + 60
            return
        super()._s_town(f, t, stay)


# ===================== ⚔ 부케: 침묵의 동굴 → 라스타바드 중앙 광장 =====================
# 죽음 → 재시작 → 경험치 복구(꼭) → 물약 → [침묵의 동굴(Safety Zone)] NPC → '중앙 광장 텔레포터' → 확인 → 도착(중앙 광장 Normal Zone) → AUTO
class RastaEye(TowerEye):
    def screen(self, f):
        self.f = f
        return super().screen(f)

    _safe_blue = IsleEye._safe_blue

    def zone(self, g):
        safe = self._safe_blue()
        if safe and self.score(g, "침묵의동굴", (870, 160, 1010, 225))[0] >= 0.58:
            return "town"
        if not safe and self.score(g, "중앙광장", (870, 160, 1010, 225))[0] >= 0.68:     # 중앙 광장 0.9~1.0 · 다른 사냥터 지역 이름 0.61 아래
            return "field"
        return "other"

    def field_npc(self):
        v, p = self.score(self.g, "중앙광장텔", (20, 110, 320, 480))
        return p if v >= 0.85 else None          # 중앙 광장 칸 1.0 · 다른 칸 0.65 아래


class RastaRevive(MenuCloseMixin, TowerRevive):
    DEST, TELE = "라스타바드 중앙 광장", "중앙 광장 텔레포터"


# ===================== 👹 본케: 마족들의 땅 → 그림자 신전 입구 =====================
# 죽으면 마족들의 땅(Safety Zone)에서 깨어남 → 복구(꼭) → 물약 → NPC → '그림자 신전 텔레포터 A' → 확인 → 그림자 신전 입구(Normal Zone) → AUTO
class ShadowEye(TowerEye):
    def screen(self, f):
        self.f = f
        return super().screen(f)

    _safe_blue = IsleEye._safe_blue

    def zone(self, g):
        safe = self._safe_blue()
        if safe and self.score(g, "마족땅", (870, 160, 1010, 225))[0] >= 0.58:
            return "town"
        if not safe and max(self.score(g, k, (870, 160, 1010, 225))[0] for k in ("그림자입구", "그림자입구2") if k in self.t) >= 0.5:
            return "field"           # 눈밭 배경이라 글자 점수가 0.58까지 떨어짐 → 그림 2장 · 기준 0.5 (다른 곳 0.38 아래)
        return "other"

    def field_npc(self):
        v, p = self.score(self.g, "그림자A텔", (20, 110, 320, 480))
        return p if v >= 0.85 else None          # 그림자 신전 텔레포터 A 칸 1.0 · 다른 칸 0.5 아래


class ShadowRevive(MenuCloseMixin, TowerRevive):
    DEST, TELE = "그림자 신전 입구", "그림자 신전 텔레포터 A"


# ===================== 👹 본케: 마족들의 땅 → 욕망의 동굴 (텔레포터 A) =====================
# 그림자 신전과 같은 마을(마족들의 땅) · NPC 목록에 '욕망의 동굴 텔레포터 A~F'가 있어서 줄 앞부분으로 줄을 찾고 끝 글자 'A'로 고름
# 목록에서 안 보이면 TowerRevive._s_npc가 살짝씩 끌어내리며 찾음
class DesireEye(ShadowEye):
    def zone(self, g):
        safe = self._safe_blue()
        if safe and self.score(g, "마족땅", (870, 160, 1010, 225))[0] >= 0.58:
            return "town"
        if not safe and "욕망입구" in self.t and max(self.score(g, k, (870, 160, 1010, 225))[0]
                                                  for k in ("욕망입구", "욕망입구2") if k in self.t) >= 0.65:     # 욕망의 동굴 입구 0.8~1.0 · 그림자 신전 입구 등 0.53 아래
            return "field"
        return "other"

    def field_npc(self):
        g = self.g
        if g is None or "욕망텔앞" not in self.t or "욕망텔A글자" not in self.t:
            return None
        x0, y0, x1, y1 = 20, 110, 320, 480
        a = g[y0:y1, x0:x1]
        tp, tl = self.t["욕망텔앞"], self.t["욕망텔A글자"]
        if a.shape[0] < tp.shape[0] or a.shape[1] < tp.shape[1]:
            return None
        r = cv2.matchTemplate(a, tp, cv2.TM_CCOEFF_NORMED)
        for _ in range(8):                                   # 줄(욕망의 동굴 텔레포터 ?) 하나씩
            _, v, _, (px, py) = cv2.minMaxLoc(r)
            if v < 0.8:
                break
            r[max(0, py - 10):py + 10, :] = -1
            lx, ly = x0 + px + 112, y0 + py - 3               # 끝 글자 자리
            b = g[max(0, ly):ly + tl.shape[0] + 6, max(0, lx):lx + tl.shape[1] + 10]
            if b.shape[0] >= tl.shape[0] and b.shape[1] >= tl.shape[1]:
                if cv2.minMaxLoc(cv2.matchTemplate(b, tl, cv2.TM_CCOEFF_NORMED))[1] >= 0.8:
                    return (x0 + px + tp.shape[1] // 2 + 8, y0 + py + tp.shape[0] // 2)
        return None


class DesireRevive(ShadowRevive):
    DEST, TELE = "욕망의 동굴", "욕망의 동굴 텔레포터 A"
