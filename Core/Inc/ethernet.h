#ifndef __ETHERNET_H
#define __ETHERNET_H

#include "main.h"          // HAL 드라이버 및 GPIO 정의
#include "wizchip_conf.h"  // WIZnet 라이브러리
#include "socket.h"

// 이더넷 초기화 함수 프로토타입
void Ethernet_Init(void);

#endif /* __ETHERNET_H */