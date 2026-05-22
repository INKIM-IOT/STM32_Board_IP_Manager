# Board IP Manager — 시스템 설계 및 통신 프로토콜 문서

> **문서 버전**: 1.0.0  
> **대상 독자**: 펌웨어 개발자, 응용 프로그램 개발자, 시스템 통합 담당자  
> **목적**: UDP 브로드캐스트 기반 임베디드 보드 탐색 및 원격 IP 설정 시스템의 전체 동작 원리, 구현 구조, 통신 프로토콜을 명확히 정의한다.

---

## 목차

1. [시스템 개요](#1-시스템-개요)
2. [시스템 구성요소](#2-시스템-구성요소)
3. [UDP 통신 프로토콜 명세 (핵심)](#3-udp-통신-프로토콜-명세-핵심)
4. [동작 흐름 — Phase별 상세 설명](#4-동작-흐름--phase별-상세-설명)
5. [PC 응용 프로그램 구조 분석](#5-pc-응용-프로그램-구조-분석)
6. [펌웨어 구조 분석](#6-펌웨어-구조-분석)
7. [하드웨어 구성 및 네트워크 설정](#7-하드웨어-구성-및-네트워크-설정)
8. [IP 영구 저장 메커니즘 (EEPROM)](#8-ip-영구-저장-메커니즘-eeprom)
9. [타이밍 및 타임아웃 파라미터](#9-타이밍-및-타임아웃-파라미터)
10. [오류 처리 및 예외 상황](#10-오류-처리-및-예외-상황)
11. [포팅 가이드 — 신규 펌웨어 적용 시 체크리스트](#11-포팅-가이드--신규-펌웨어-적용-시-체크리스트)

---

## 1. 시스템 개요

### 해결하는 문제

동일한 네트워크 대역(예: `192.168.1.x`)에 여러 대의 임베디드 보드가 연결되어 있을 때, **각 보드의 IP를 사전에 알지 못하는 상태**에서도 모든 보드를 자동으로 탐색하고, 원하는 보드의 IP를 원격으로 재설정할 수 있는 시스템이다.

```
 ┌─────────────────────────────────────────────────────┐
 │        동일 네트워크 서브넷 (예: 192.168.1.124)       │
 │                                                     │
 │   [PC / Board IP Manager]                           │
 │         │                                           │
 │         │  UDP Broadcast (255.255.255.255:5000)     │
 │         ├──────────────────────────────────────►    │
 │         │                                           │
 │         │◄─────────────── ACK (Board A: .100) ───   │
 │         │◄─────────────── ACK (Board B: .124) ───   │
 │         │◄─────────────── ACK (Board C: .200) ───   │
 │                                                     │
 └─────────────────────────────────────────────────────┘
```

### 핵심 특징

| 특징 | 내용 |
|---|---|
| 통신 방식 | UDP (비연결형) 브로드캐스트 |
| 탐색 포트 | 5000번 (가변) |
| 정렬 기준 | IP 4번째 옥텟(마지막 필드) 오름차순 |
| IP 저장소 | STM32L0 내부 Data EEPROM (0x08080000) |
| 보드 재시작 | IP 변경 후 소프트웨어 리셋(`NVIC_SystemReset`) |
| PC 도구 | Python (tkinter) / Windows `.exe` 모두 지원 |

---

## 2. 시스템 구성요소

```
Board IP Manager System
│
├── PC 응용 프로그램 (board_ip_manager.py)
│   ├── UDP 통신 레이어     ← discover_boards(), set_board_ip()
│   ├── 데이터 파싱         ← _parse_discover()
│   └── GUI (tkinter)       ← App 클래스
│
└── 임베디드 펌웨어 (STM32L073 + W5500) 
    ├── board_config.h      ← 기본 네트워크 파라미터 (MAC, IP, SN, GW, DNS)
    ├── ethernet.c/.h       ← W5500 SPI 드라이버, 이더넷 초기화, EEPROM IP 복원
    ├── user_function.c/.h  ← UDP_Config_Server(), Save_IP_To_EEPROM()
    └── main.c              ← 메인 루프에서 UDP_Config_Server() 반복 호출
```

---

## 3. UDP 통신 프로토콜 명세 (핵심)

> ⚠️ **이 섹션이 가장 중요합니다.** 신규 보드 펌웨어를 이 시스템과 연동하려면 아래 두 가지 커맨드를 정확히 구현해야 합니다.

### 3.1 공통 규칙

| 항목 | 값 |
|---|---|
| 전송 계층 | UDP |
| 포트 번호 | **5000** (보드 수신 포트, 변경 시 `board_config.h`의 `TARGET_PORT` 수정) |
| 인코딩 | ASCII (UTF-8 호환) |
| 구분자 | 쉼표 `,` |
| 키-값 형식 | `KEY:VALUE` |
| 최대 패킷 크기 | 보드 수신 버퍼 128 bytes, PC 수신 버퍼 512 bytes |

---

### 3.2 커맨드 1 — 보드 탐색 (DISCOVER)

#### ① PC → 보드 (브로드캐스트 요청)

```
전송 대상: 255.255.255.255 : 5000
전송 내용: CMD:DISCOVER
```

| 필드 | 값 | 설명 |
|---|---|---|
| `CMD:DISCOVER` | 고정 문자열 | 네트워크 내 모든 보드에게 응답 요청 |

**예시:**
```
CMD:DISCOVER
```

#### ② 보드 → PC (유니캐스트 응답)

보드는 요청을 수신하면 자신의 정보를 **요청자(PC)의 IP와 포트**로 직접 회신한다.

```
전송 대상: 요청한 PC의 IP : 요청 시 사용된 PC의 포트
전송 내용: ACK:DISCOVER,MAC:<MAC주소>,IP:<현재IP>,VER:<펌웨어버전>
```

| 필드 | 키 | 형식 | 예시 |
|---|---|---|---|
| 응답 구분자 | `ACK:DISCOVER` | 고정 | `ACK:DISCOVER` |
| MAC 주소 | `MAC` | `XX:XX:XX:XX:XX:XX` (16진수 대문자) | `AA:BB:CC:DD:EE:FF` |
| 현재 IP | `IP` | `X.X.X.X` | `192.168.1.100` |
| 펌웨어 버전 | `VER` | 임의 문자열 | `1.0.0` |

**예시:**
```
ACK:DISCOVER,MAC:AA:BB:CC:DD:EE:FF,IP:192.168.1.100,VER:1.0.0
```

**펌웨어 구현 위치** (`user_function.c` → `UDP_Config_Server()`):
```c
// 수신 메시지에 "CMD:DISCOVER"가 포함되어 있으면 응답
if (strstr((char*)rx_buf, "CMD:DISCOVER") != NULL)
{
    uint8_t mac[6]; getSHAR(mac);   // W5500에서 MAC 읽기
    uint8_t ip[4];  getSIPR(ip);    // W5500에서 현재 IP 읽기

    sprintf((char*)tx_buf,
        "ACK:DISCOVER,MAC:%02X:%02X:%02X:%02X:%02X:%02X,IP:%d.%d.%d.%d,VER:%s",
        mac[0], mac[1], mac[2], mac[3], mac[4], mac[5],
        ip[0], ip[1], ip[2], ip[3], FW_VERSION);

    sendto(SOCKET_NUM, tx_buf, strlen((char*)tx_buf), dest_ip, dest_port);
}
```

---

### 3.3 커맨드 2 — IP 변경 (SET_IP)

#### ① PC → 보드 (유니캐스트 명령)

PC는 변경 대상 보드의 **현재 IP로 직접 전송**한다 (브로드캐스트 아님).

```
전송 대상: <보드의 현재 IP> : 5000
전송 내용: CMD:SET_IP,<새로운 IP주소>
```

| 필드 | 형식 | 예시 |
|---|---|---|
| 커맨드 | `CMD:SET_IP,` (고정 접두사) | `CMD:SET_IP,` |
| 새 IP 주소 | `X.X.X.X` (옥텟 점 표기) | `192.168.1.200` |

**예시:**
```
CMD:SET_IP,192.168.1.200
```

#### ② 보드 → PC (응답 — IP 저장 및 재부팅 전)

보드는 EEPROM 저장과 시스템 재시작 직전에 ACK를 전송한다.

```
전송 대상: 요청한 PC의 IP : 요청 시 사용된 PC의 포트
전송 내용: ACK:SET_IP_OK
```

| 응답 | 의미 |
|---|---|
| `ACK:SET_IP_OK` | IP 파싱 성공. EEPROM 저장 후 재부팅 예정 |
| (응답 없음 / 타임아웃) | 보드 미연결, 포트 미수신, 패킷 손실 등 오류 |

**예시:**
```
ACK:SET_IP_OK
```

**펌웨어 구현 위치** (`user_function.c` → `UDP_Config_Server()`):
```c
else if (strstr((char*)rx_buf, "CMD:SET_IP,") != NULL)
{
    // "CMD:SET_IP," 이후의 문자열에서 IP 파싱
    char* ip_start = strstr((char*)rx_buf, "CMD:SET_IP,") + 11;

    int ip0, ip1, ip2, ip3;
    if (sscanf(ip_start, "%d.%d.%d.%d", &ip0, &ip1, &ip2, &ip3) == 4)
    {
        uint8_t new_ip[4] = {ip0, ip1, ip2, ip3};

        sprintf((char*)tx_buf, "ACK:SET_IP_OK");
        sendto(SOCKET_NUM, tx_buf, strlen((char*)tx_buf), dest_ip, dest_port);

        HAL_Delay(100);             // ACK 전송 완료 대기
        Save_IP_To_EEPROM(new_ip);  // EEPROM에 기록
        NVIC_SystemReset();         // 소프트웨어 리셋
    }
}
```

---

### 3.4 프로토콜 전체 시퀀스 다이어그램

```
PC (Board IP Manager)                  Board A             Board B
        │                                 │                   │
        │── CMD:DISCOVER ────────────────►│                   │
        │   (255.255.255.255:5000)        │                   │
        │                                 │                   │
        │◄─ ACK:DISCOVER,MAC:...,         │                   │
        │   IP:192.168.1.100,VER:1.0.0 ── │                   │
        │                                 │                   │
        │◄─────────────────────────── ACK:DISCOVER,MAC:...,   │
        │                            IP:192.168.1.100,VER:1.0.0
        │                                 │                   │
        │   [사용자가 Board B 선택, 새 IP: 192.168.1.50 입력]   │
        │                                 │                   │
        │── CMD:SET_IP,192.168.1.50 ──────────────────────── ►│
        │   (192.168.1.100:5000 유니캐스트)                    │
        │                                 │                   │
        │◄──────────────────────────── ACK:SET_IP_OK ─────────│
        │                                 │                   │
        │                                 │          [EEPROM 저장]
        │                                 │          [NVIC_SystemReset]
        │                                 │                   │ (재부팅)
        │                                 │                   │ (새 IP: 192.168.1.50 적용)
```

---

## 4. 동작 흐름 — Phase별 상세 설명

### Phase 1 — 보드 탐색 (PC → 브로드캐스트)

1. 사용자가 PC 앱에서 **"▶ 브로드캐스트 탐색"** 버튼 클릭
2. `discover_boards()` 함수가 별도 스레드에서 실행
3. UDP 소켓 생성 (`SO_BROADCAST` 옵션 활성화)
4. `CMD:DISCOVER` 패킷을 `255.255.255.255:5000`으로 전송
5. 이후 **2.0초**(SCAN_TIMEOUT) 동안 응답 대기

### Phase 2 — 보드 응답 수집 (보드 → PC)

1. 각 보드는 메인 루프에서 `UDP_Config_Server()`를 반복 호출
2. `getSn_RX_RSR(SOCKET_NUM) > 0` 조건 확인 (수신 데이터 존재 여부)
3. `recvfrom()`으로 패킷 수신 및 발신자 IP/포트 저장
4. `strstr(rx_buf, "CMD:DISCOVER")`로 커맨드 식별
5. MAC, IP, 펌웨어 버전을 ACK 패킷으로 조합하여 PC로 `sendto()`

### Phase 3 — 데이터 파싱 및 정렬 (PC)

1. `_parse_discover()` 함수가 ACK 문자열을 파싱하여 `dict` 반환
2. MAC 기준으로 중복 제거 (`found_macs` set 활용)
3. IP 4번째 옥텟 값을 정수로 변환하여 **오름차순 정렬**
4. GUI Treeview에 실시간 반영 (응답 수신 시마다 즉시 갱신)

```python
# 정렬 로직 (board_ip_manager.py)
self.boards.sort(key=lambda b: int(b["ip"].split(".")[-1]))
```

### Phase 4 — 보드 선택 및 IP 변경 명령 (PC → 유니캐스트)

1. 사용자가 Treeview에서 대상 보드 선택
2. 우측 패널에 현재 IP, MAC 자동 입력
3. 새 IP 4개 옥텟 입력 (0~255 범위 자동 클램핑)
4. **"IP 변경 및 재부팅 ▶"** 클릭 시 유효성 검사 수행
   - 4개 필드 모두 숫자인지 확인
   - 각 값이 0~255 범위인지 확인
   - 현재 IP와 동일하지 않은지 확인
5. `CMD:SET_IP,<new_ip>` 패킷을 현재 보드 IP의 `5000`포트로 전송
6. 최대 **3.0초**(APPLY_TIMEOUT) 동안 ACK 대기

### Phase 5 — 보드 IP 갱신 및 재시작 (보드)

1. `CMD:SET_IP,` 커맨드 수신 후 포인터 연산으로 IP 문자열 추출
2. `sscanf()`로 4개 옥텟 파싱 및 정수 유효성 확인
3. `ACK:SET_IP_OK` 응답 전송 (재부팅 전 마지막 통신)
4. `HAL_Delay(100)` — ACK 패킷 전송 완료 대기
5. `Save_IP_To_EEPROM(new_ip)` — STM32 내부 EEPROM에 바이트 단위 기록
6. `NVIC_SystemReset()` — 소프트웨어 리셋
7. 부팅 후 `Ethernet_Init()`에서 EEPROM 값을 읽어 새 IP로 네트워크 스택 초기화

---

## 5. PC 응용 프로그램 구조 분석

### 파일 구조

```
board_ip_manager.py
│
├── [설정 상수]
│   ├── UDP_PORT       = 5000
│   ├── BROADCAST_ADDR = "255.255.255.255"
│   ├── SCAN_TIMEOUT   = 2.0 초
│   ├── SOCKET_TIMEOUT = 0.3 초  (recvfrom 블로킹 타임아웃)
│   └── APPLY_TIMEOUT  = 3.0 초
│
├── [UDP 통신 레이어]
│   ├── discover_boards(on_found, on_done)  ← 탐색 (별도 스레드)
│   ├── set_board_ip(target_ip, new_ip, on_result)  ← IP 변경 (별도 스레드)
│   └── _parse_discover(msg, sender_ip)  ← ACK 파싱
│
└── [GUI — App 클래스 (tk.Tk 상속)]
    ├── _build_ui()         ← 위젯 생성
    ├── start_scan()        ← 탐색 시작
    ├── _on_board_found()   ← 보드 발견 콜백 (메인 스레드 전환)
    ├── _on_scan_done()     ← 탐색 완료 콜백
    ├── _refresh_tree()     ← Treeview 갱신
    ├── _on_select()        ← 보드 선택 이벤트
    ├── apply_ip()          ← IP 변경 실행
    └── _on_apply_result()  ← IP 변경 결과 콜백
```

### 스레드 모델

```
메인 스레드 (tkinter 이벤트 루프)
    │
    ├── start_scan() 호출
    │       └── threading.Thread → discover_boards._run() [데몬 스레드]
    │               └── 결과를 self.after(0, callback) 로 메인 스레드에 전달
    │
    └── apply_ip() 호출
            └── threading.Thread → set_board_ip._run() [데몬 스레드]
                    └── 결과를 self.after(0, callback) 로 메인 스레드에 전달
```

> **핵심**: UDP I/O는 반드시 별도 스레드에서 수행하여 GUI 블로킹을 방지한다. 결과 콜백은 `self.after(0, ...)` 를 통해 tkinter 메인 스레드로 안전하게 전달된다.

### GUI 화면 구성

```
┌───────────────────────────────────────────────────────┐
│  Board IP Manager       [상태 텍스트] [탐색 버튼]      
├────────────────────┬──────────────────────────────────
│ 발견된 보드         │  보드 설정                       
│ (마지막 필드 정렬)  │                                  
│                    │  현재 IP:  192.168.1.100         
│  # │ IP 주소  │ VER │  MAC:     18:A5:...             
│ 100│192.168.1.100│v1.0│  ─────────────────────────────
│►124│192.168.1.124│v1.0│  변경 IP: [192].[168].[1].[  ]
│ 200│192.168.1.200│v1.0│                              
│    │            │    │  [  IP 변경 및 재부팅 ▶  ]     
├────────────────────┴──────────────────────────────────
│ 통신 로그                                             
│ [14:23:01] 브로드캐스트 전송: CMD:DISCOVER             
│ [14:23:01] 응답 수신: IP=192.168.1.124 MAC=...        
└───────────────────────────────────────────────────────┘
```

---

## 6. 펌웨어 구조 분석

### 파일별 역할

| 파일 | 역할 |
|---|---|
| `board_config.h` | 기본 MAC/IP/서브넷/게이트웨이/DNS 설정값 정의 |
| `ethernet.h/.c` | W5500 SPI 드라이버 콜백, 이더넷 초기화, EEPROM IP 복원 |
| `user_function.h/.c` | UDP 서버 메인 로직, EEPROM IP 저장 |
| `main.h/.c` | STM32 HAL 초기화, 메인 루프 |

### 메인 루프 흐름

```c
// main.c — 무한 루프
while (1)
{
    UDP_Config_Server();   // Non-blocking, 소켓 상태 폴링 방식
}
```

`UDP_Config_Server()`는 소켓 상태 머신 방식으로 동작한다:

```
getSn_SR(SOCKET_NUM) 확인
    │
    ├── SOCK_CLOSED
    │       └── socket(SOCKET_NUM, Sn_MR_UDP, 5000, 0)  → UDP 소켓 개방
    │
    └── SOCK_UDP
            └── getSn_RX_RSR() > 0 ?
                    ├── No  → 즉시 리턴 (Non-blocking)
                    └── Yes → recvfrom() → 커맨드 파싱 → 응답
```

---

## 7. 하드웨어 구성 및 네트워크 설정

### MCU 및 이더넷 칩

| 항목 | 사양 |
|---|---|
| MCU | STM32L073 (ARM Cortex-M0+, 저전력) |
| 이더넷 칩 | W5500 (WIZnet, SPI 인터페이스, 하드웨어 TCP/IP 스택 내장) |
| SPI 인터페이스 | SPI1, CPOL=Low, CPHA=1Edge, MSB First, Prescaler=4 |
| CS 핀 | PA4 (W5500_CS_Pin) |

### 기본 네트워크 파라미터 (`board_config.h`)

```c
#define BOARD_MAC_ADDRESS   {0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF}
#define BOARD_IP_ADDRESS    {192, 168, 1, 100}
#define BOARD_SN_MASK       {255, 255, 255, 0}
#define BOARD_GW_ADDRESS    {192, 168, 1, 1}
#define BOARD_DNS_ADDRESS   {8, 8, 8, 8}

#define TARGET_PORT   5000   // UDP 리스닝 포트
#define SOCKET_NUM    0      // W5500 소켓 번호 (0~7)
#define FW_VERSION    "1.0.0"
```

> **주의**: `BOARD_MAC_ADDRESS`는 네트워크에서 보드를 유일하게 식별하는 값이다. 동일 MAC을 가진 보드가 여러 대 존재하면 PC 앱에서 중복 제거로 인해 한 대만 보인다. 보드별로 반드시 다른 MAC을 부여해야 한다.

### W5500 소켓 메모리 배분

```c
uint8_t memsize[2][8] = {{2,2,2,2,2,2,2,2},{2,2,2,2,2,2,2,2}};
// [0]: TX 버퍼 크기 (소켓 0~7 각각 2KB)
// [1]: RX 버퍼 크기 (소켓 0~7 각각 2KB)
```

---

## 8. IP 영구 저장 메커니즘 (EEPROM)

STM32L073은 내부 Data EEPROM 영역을 갖는다. IP 주소 4바이트를 이 영역에 저장하여 전원 차단 후에도 설정이 유지된다.

### EEPROM 주소

```c
#define EEPROM_IP_ADDR  0x08080000  // STM32L0 Data EEPROM 시작 주소
```

### 저장 로직 (`Save_IP_To_EEPROM`)

```c
void Save_IP_To_EEPROM(uint8_t* new_ip)
{
    HAL_FLASHEx_DATAEEPROM_Unlock();
    for (int i = 0; i < 4; i++) {
        HAL_FLASHEx_DATAEEPROM_Program(
            FLASH_TYPEPROGRAMDATA_BYTE,  // 바이트 단위 기록
            EEPROM_IP_ADDR + i,
            new_ip[i]
        );
    }
    HAL_FLASHEx_DATAEEPROM_Lock();
}
```

### 부팅 시 복원 로직 (`Ethernet_Init`)

```
부팅
 │
 └── EEPROM 4바이트 읽기 (b0~b3)
         │
         ├── 모두 0xFF ? (Erase 상태 = 저장된 적 없음)
         │       └── board_config.h의 기본 IP 사용 (192.168.1.124)
         │
         └── 저장된 값 존재
                 └── EEPROM 값을 W5500 네트워크 설정에 적용
```

**초기화 판별 조건:**
```c
if (b0 != 0xFF || b1 != 0xFF || b2 != 0xFF || b3 != 0xFF)
{
    // 저장된 IP 사용
}
else
{
    // 기본 IP 사용
}
```

### EEPROM 초기화 방법

보드를 공장 기본값(board_config.h의 IP)으로 되돌리려면 아래 코드를 한 번 실행한다:

```c
// ethernet.c에 주석으로 포함된 초기화 코드 활성화
HAL_FLASHEx_DATAEEPROM_Unlock();
HAL_FLASHEx_DATAEEPROM_Program(FLASH_TYPEPROGRAMDATA_WORD, EEPROM_IP_ADDR, 0xFFFFFFFF);
HAL_FLASHEx_DATAEEPROM_Program(FLASH_TYPEPROGRAMDATA_WORD, EEPROM_GW_ADDR, 0xFFFFFFFF);
HAL_FLASHEx_DATAEEPROM_Lock();
```

---

## 9. 타이밍 및 타임아웃 파라미터

| 파라미터 | 값 | 위치 | 설명 |
|---|---|---|---|
| `SCAN_TIMEOUT` | 2.0초 | PC (`board_ip_manager.py`) | DISCOVER 브로드캐스트 후 응답 수집 시간 |
| `SOCKET_TIMEOUT` | 0.3초 | PC (`board_ip_manager.py`) | recvfrom() 단위 블로킹 타임아웃 |
| `APPLY_TIMEOUT` | 3.0초 | PC (`board_ip_manager.py`) | SET_IP ACK 대기 최대 시간 |
| `HAL_Delay(100)` | 100ms | 펌웨어 (`user_function.c`) | ACK 전송 완료 후 재부팅 전 대기 |
| SPI Transmit 타임아웃 | 10ms | 펌웨어 (`ethernet.c`) | W5500 SPI 통신 타임아웃 |

> **조정 가이드**: 네트워크 지연이 큰 환경(무선 AP 경유 등)에서는 `SCAN_TIMEOUT`을 3~5초로 늘리는 것을 권장한다.

---

## 10. 오류 처리 및 예외 상황

### PC 측 오류 처리

| 상황 | 처리 방식 |
|---|---|
| DISCOVER 응답 없음 | 2초 후 "0개 보드 발견" 메시지 표시 |
| 중복 MAC 응답 | `found_macs` set으로 자동 필터링 |
| SET_IP 응답 타임아웃 | "응답 없음 (타임아웃)" 오류 메시지 표시 |
| 잘못된 IP 입력 | 적용 버튼 클릭 시 유효성 검사 후 에러 다이얼로그 |
| 현재 IP와 동일한 IP 입력 | "변경 없음" 안내 다이얼로그 표시 |

### 펌웨어 측 오류 처리

| 상황 | 처리 방식 |
|---|---|
| W5500 초기화 실패 | `NVIC_SystemReset()` 즉시 재부팅 |
| sscanf() IP 파싱 실패 | ACK 전송 없이 무시 (SET_IP 명령 미실행) |
| 소켓이 닫힌 경우 | 다음 루프 사이클에서 소켓 재개방 |

---

## 11. 포팅 가이드 — 신규 펌웨어 적용 시 체크리스트

새로운 보드나 다른 MCU/이더넷 칩에 이 시스템을 적용하려면 아래 항목을 구현해야 한다.

### 필수 구현 사항

- **UDP 소켓 개방**: 포트 `5000`(또는 `TARGET_PORT`)에서 UDP 수신 대기
- **DISCOVER 처리**: 수신 패킷에 `CMD:DISCOVER` 문자열 포함 시 아래 형식으로 응답
  ```
  ACK:DISCOVER,MAC:<XX:XX:XX:XX:XX:XX>,IP:<X.X.X.X>,VER:<버전>
  ```
- **SET_IP 처리**: 수신 패킷에 `CMD:SET_IP,` 문자열 포함 시 IP 파싱 후 `ACK:SET_IP_OK` 응답
- **IP 영구 저장**: 변경된 IP를 비휘발성 메모리(EEPROM, Flash, NVRAM 등)에 저장
- **재시작**: IP 저장 완료 후 시스템 재시작으로 새 IP 적용

### 설정 변경 시 참조 위치

| 변경 항목 | PC 측 | 펌웨어 측 |
|---|---|---|
| UDP 포트 번호 | `board_ip_manager.py` → `UDP_PORT` | `board_config.h` → `TARGET_PORT` |
| 탐색 대기 시간 | `board_ip_manager.py` → `SCAN_TIMEOUT` | 해당 없음 |
| 기본 IP 주소 | 해당 없음 | `board_config.h` → `BOARD_IP_ADDRESS` |
| 기본 MAC 주소 | 해당 없음 | `board_config.h` → `BOARD_MAC_ADDRESS` |
| 펌웨어 버전 표시 | 해당 없음 | `board_config.h` → `FW_VERSION` |
| W5500 소켓 번호 | 해당 없음 | `board_config.h` → `SOCKET_NUM` |

---
