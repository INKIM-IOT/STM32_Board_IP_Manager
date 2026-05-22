"""
Board IP Manager
----------------
UDP 브로드캐스트로 동일 대역의 보드를 탐색하고 IP를 원격 변경하는 도구.
표준 라이브러리만 사용 (별도 pip install 불필요)

사용법:
    python board_ip_manager.py
    외부 프로그램 BoardIPManager.exe로도 실행 가능 (윈도우에서 .exe 더블클릭)
"""

import tkinter as tk
from tkinter import ttk, messagebox
import socket
import threading
import time

# ─────────────────────────────────────────────
#  설정값 (필요시 여기만 수정)
# ─────────────────────────────────────────────
UDP_PORT        = 5000       # 보드가 리스닝하는 포트
BROADCAST_ADDR  = "255.255.255.255"
SCAN_TIMEOUT    = 2.0        # 브로드캐스트 후 응답 대기 시간(초)
SOCKET_TIMEOUT  = 0.3        # recvfrom 블로킹 타임아웃
APPLY_TIMEOUT   = 3.0        # SET_IP ACK 대기 시간(초)

# ─────────────────────────────────────────────
#  UDP 통신 레이어
# ─────────────────────────────────────────────
def discover_boards(on_found: callable, on_done: callable):
    """
    CMD:DISCOVER 브로드캐스트 전송 후 SCAN_TIMEOUT 동안 응답 수집
    응답이 올 때마다 on_found(board_dict) 호출
    완료 시 on_done(count) 호출
    별도 스레드에서 실행
    """
    def _run():
        found_macs = set()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(SOCKET_TIMEOUT)
        sock.bind(("", 0))

        try:
            sock.sendto(b"CMD:DISCOVER", (BROADCAST_ADDR, UDP_PORT))
            deadline = time.time() + SCAN_TIMEOUT

            while time.time() < deadline:
                try:
                    data, addr = sock.recvfrom(512)
                    msg = data.decode(errors="ignore")
                    if msg.startswith("ACK:DISCOVER"):
                        board = _parse_discover(msg, addr[0])
                        if board and board["mac"] not in found_macs:
                            found_macs.add(board["mac"])
                            on_found(board)
                except socket.timeout:
                    pass
        finally:
            sock.close()
            on_done(len(found_macs))

    threading.Thread(target=_run, daemon=True).start()


def set_board_ip(target_ip: str, new_ip: str, on_result: callable):
    """
    CMD:SET_IP,<new_ip> 전송 후 ACK 대기.
    결과를 on_result(success: bool, msg: str) 로 콜백.
    별도 스레드에서 실행됨.
    """
    def _run():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(APPLY_TIMEOUT)
        try:
            cmd = f"CMD:SET_IP,{new_ip}".encode()
            sock.sendto(cmd, (target_ip, UDP_PORT))
            data, _ = sock.recvfrom(256)
            msg = data.decode(errors="ignore")
            if "ACK:SET_IP_OK" in msg:
                on_result(True, "ACK:SET_IP_OK 수신 — 보드가 재부팅됩니다.")
            else:
                on_result(False, f"예상치 못한 응답: {msg}")
        except socket.timeout:
            on_result(False, "응답 없음 (타임아웃) — 보드 연결을 확인하세요.")
        except Exception as e:
            on_result(False, str(e))
        finally:
            sock.close()

    threading.Thread(target=_run, daemon=True).start()


def _parse_discover(msg: str, sender_ip: str) -> dict | None:
    """ACK:DISCOVER 메시지를 파싱해 dict 반환"""
    try:
        parts = {p.split(":")[0]: ":".join(p.split(":")[1:]) for p in msg.split(",") if ":" in p}
        return {
            "ip":  parts.get("IP", sender_ip),
            "mac": parts.get("MAC", "??:??:??:??:??:??"),
            "ver": parts.get("VER", "?"),
        }
    except Exception:
        return None


# ─────────────────────────────────────────────
#  GUI
# ─────────────────────────────────────────────
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Board IP Manager")
        self.geometry("640x520")
        self.resizable(True, True)
        self.minsize(560, 440)

        self.boards: list[dict] = []   # {"ip", "mac", "ver"}
        self.selected_idx: int | None = None

        self._build_ui()
        self._log("UDP Board Manager 시작됨. 포트 " + str(UDP_PORT) + " 대기.")

    # ── UI 구성 ────────────────────────────────
    def _build_ui(self):
        # 상단 툴바
        toolbar = tk.Frame(self, pady=8, padx=12)
        toolbar.pack(fill="x")

        tk.Label(toolbar, text="Board IP Manager", font=("", 13, "bold")).pack(side="left")

        self.btn_scan = tk.Button(
            toolbar, text="▶  브로드캐스트 탐색",
            command=self.start_scan, padx=10
        )
        self.btn_scan.pack(side="right")

        self.lbl_status = tk.Label(toolbar, text="", fg="gray", font=("", 9))
        self.lbl_status.pack(side="right", padx=10)

        # 메인 영역 (좌: 보드 리스트 / 우: 설정 패널)
        main = tk.Frame(self, padx=12)
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=2, minsize=220)
        main.columnconfigure(1, weight=3, minsize=260)
        main.rowconfigure(0, weight=1)

        # ── 좌: 보드 리스트
        lf_list = tk.LabelFrame(main, text="발견된 보드  (마지막 필드값 기준 정렬)", padx=6, pady=6)
        lf_list.grid(row=0, column=0, sticky="nsew", padx=(0,6), pady=4)
        lf_list.rowconfigure(0, weight=1)
        lf_list.columnconfigure(0, weight=1)

        cols = ("octet", "ip", "ver")
        self.tree = ttk.Treeview(lf_list, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("octet", text="#")
        self.tree.heading("ip",    text="IP 주소")
        self.tree.heading("ver",   text="버전")
        self.tree.column("octet", width=36, anchor="center", stretch=False)
        self.tree.column("ip",    width=130)
        self.tree.column("ver",   width=52,  anchor="center")
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        sb = ttk.Scrollbar(lf_list, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)

        # ── 우: 설정 패널
        lf_edit = tk.LabelFrame(main, text="보드 설정", padx=10, pady=10)
        lf_edit.grid(row=0, column=1, sticky="nsew", pady=4)

        # 현재 IP
        tk.Label(lf_edit, text="현재 IP", anchor="w", width=9).grid(row=0, column=0, sticky="w", pady=4)
        self.lbl_cur_ip = tk.Label(lf_edit, text="-", fg="gray", font=("Courier", 10))
        self.lbl_cur_ip.grid(row=0, column=1, sticky="w")

        # MAC
        tk.Label(lf_edit, text="MAC", anchor="w", width=9).grid(row=1, column=0, sticky="w", pady=4)
        self.lbl_mac = tk.Label(lf_edit, text="-", fg="gray", font=("Courier", 10))
        self.lbl_mac.grid(row=1, column=1, sticky="w")

        # 구분선
        ttk.Separator(lf_edit, orient="horizontal").grid(row=2, column=0, columnspan=2, sticky="ew", pady=8)

        # 새 IP 입력
        tk.Label(lf_edit, text="변경 IP", anchor="w", width=9).grid(row=3, column=0, sticky="w")
        ip_frame = tk.Frame(lf_edit)
        ip_frame.grid(row=3, column=1, sticky="w")

        self.ip_vars = [tk.StringVar() for _ in range(4)]
        for i, var in enumerate(self.ip_vars):
            e = tk.Entry(ip_frame, textvariable=var, width=4, justify="center", font=("Courier", 11))
            e.pack(side="left")
            e.bind("<FocusOut>", lambda ev, v=var: self._clamp_octet(v))
            if i < 3:
                tk.Label(ip_frame, text=".").pack(side="left")

        # 적용 버튼
        self.btn_apply = tk.Button(
            lf_edit, text="IP 변경 및 재부팅  ▶",
            command=self.apply_ip, state="disabled",
            padx=8, pady=4
        )
        self.btn_apply.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(14, 0))

        self.lbl_apply_status = tk.Label(lf_edit, text="", fg="gray", font=("", 9), wraplength=220)
        self.lbl_apply_status.grid(row=5, column=0, columnspan=2, sticky="w", pady=(4,0))

        # ── 하단 로그
        lf_log = tk.LabelFrame(self, text="통신 로그", padx=6, pady=4)
        lf_log.pack(fill="x", padx=12, pady=(0,10))

        self.log_text = tk.Text(lf_log, height=6, state="disabled",
                                font=("Courier", 9), wrap="none", relief="flat")
        self.log_text.pack(fill="x")
        self.log_text.tag_config("ok",   foreground="#2a7a50")
        self.log_text.tag_config("err",  foreground="#a33030")
        self.log_text.tag_config("info", foreground="#1a5fa8")

    # ── 보드 탐색 ──────────────────────────────
    def start_scan(self):
        self.boards.clear()
        self.selected_idx = None
        self.tree.delete(*self.tree.get_children())
        self.btn_scan.config(state="disabled", text="탐색 중...")
        self._set_status("CMD:DISCOVER 브로드캐스트 전송 중...")
        self._log(f"브로드캐스트 전송: CMD:DISCOVER → {BROADCAST_ADDR}:{UDP_PORT}", "info")
        self._clear_edit_panel()

        discover_boards(
            on_found=lambda b: self.after(0, self._on_board_found, b),
            on_done =lambda n: self.after(0, self._on_scan_done, n),
        )

    def _on_board_found(self, board: dict):
        self.boards.append(board)
        # 마지막 필드값 기준 정렬
        self.boards.sort(key=lambda b: int(b["ip"].split(".")[-1]))
        self._refresh_tree()
        self._log(f"응답 수신: IP={board['ip']}  MAC={board['mac']}  VER={board['ver']}", "ok")
        self._set_status(f"{len(self.boards)}개 보드 발견됨...")

    def _on_scan_done(self, count: int):
        self.btn_scan.config(state="normal", text="▶  브로드캐스트 탐색")
        self._set_status(f"탐색 완료 — {count}개 보드 발견")
        self._log(f"탐색 완료. 총 {count}개 보드.", "info")

    def _refresh_tree(self):
        sel_ip = self.boards[self.selected_idx]["ip"] if self.selected_idx is not None else None
        self.tree.delete(*self.tree.get_children())
        for b in self.boards:
            octet = b["ip"].split(".")[-1]
            iid = self.tree.insert("", "end", values=(octet, b["ip"], f"v{b['ver']}"))
            if b["ip"] == sel_ip:
                self.tree.selection_set(iid)

    # ── 보드 선택 ──────────────────────────────
    def _on_select(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            return
        ip = self.tree.item(sel[0])["values"][1]
        idx = next((i for i, b in enumerate(self.boards) if b["ip"] == ip), None)
        if idx is None:
            return
        self.selected_idx = idx
        b = self.boards[idx]
        self.lbl_cur_ip.config(text=b["ip"], fg="black")
        self.lbl_mac.config(text=b["mac"], fg="black")
        parts = b["ip"].split(".")
        for i, var in enumerate(self.ip_vars):
            var.set(parts[i])
        self.btn_apply.config(state="normal")
        self.lbl_apply_status.config(text="")
        self._log(f"보드 선택: {b['ip']}  (MAC: {b['mac']})", "info")

    # ── IP 변경 적용 ───────────────────────────
    def apply_ip(self):
        if self.selected_idx is None:
            return
        b = self.boards[self.selected_idx]
        new_ip = ".".join(v.get().strip() for v in self.ip_vars)

        # 유효성 검사
        parts = new_ip.split(".")
        if len(parts) != 4 or not all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
            messagebox.showerror("입력 오류", f"유효하지 않은 IP 주소입니다: {new_ip}")
            return
        if new_ip == b["ip"]:
            messagebox.showinfo("변경 없음", "현재 IP와 동일합니다.")
            return

        self.btn_apply.config(state="disabled", text="전송 중...")
        self.lbl_apply_status.config(text="", fg="gray")
        self._log(f"CMD:SET_IP,{new_ip} → {b['ip']}:{UDP_PORT} 전송", "info")

        set_board_ip(
            target_ip=b["ip"],
            new_ip=new_ip,
            on_result=lambda ok, msg: self.after(0, self._on_apply_result, ok, msg, b, new_ip),
        )

    def _on_apply_result(self, success: bool, msg: str, board: dict, new_ip: str):
        self.btn_apply.config(state="normal", text="IP 변경 및 재부팅  ▶")
        if success:
            self._log(msg, "ok")
            self.lbl_apply_status.config(text=f"✔ {msg}", fg="#2a7a50")
            # 리스트에서 IP 갱신 후 재정렬
            board["ip"] = new_ip
            self.boards.sort(key=lambda b: int(b["ip"].split(".")[-1]))
            self.selected_idx = next(i for i, b in enumerate(self.boards) if b["mac"] == board["mac"])
            self._refresh_tree()
            self.lbl_cur_ip.config(text=new_ip)
        else:
            self._log(f"오류: {msg}", "err")
            self.lbl_apply_status.config(text=f"✖ {msg}", fg="#a33030")

    # ── 헬퍼 ───────────────────────────────────
    def _clear_edit_panel(self):
        self.lbl_cur_ip.config(text="-", fg="gray")
        self.lbl_mac.config(text="-", fg="gray")
        for v in self.ip_vars:
            v.set("")
        self.btn_apply.config(state="disabled")
        self.lbl_apply_status.config(text="")

    def _set_status(self, text: str):
        self.lbl_status.config(text=text)

    def _clamp_octet(self, var: tk.StringVar):
        val = var.get().strip()
        if val.isdigit():
            var.set(str(max(0, min(255, int(val)))))

    def _log(self, msg: str, tag: str = ""):
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {msg}\n"
        self.log_text.config(state="normal")
        self.log_text.insert("end", line, tag)
        self.log_text.see("end")
        self.log_text.config(state="disabled")


# ─────────────────────────────────────────────
#  진입점
# ─────────────────────────────────────────────
if __name__ == "__main__":
    app = App()
    app.mainloop()
