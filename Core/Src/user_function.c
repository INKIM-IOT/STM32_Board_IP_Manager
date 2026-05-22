#include "user_function.h"
#include <string.h>
#include <stdio.h>
#include "socket.h"
#include "board_config.h"

#define EEPROM_IP_ADDR 0x08080000
#define EEPROM_GW_ADDR 0x08080004

// extern
extern I2C_HandleTypeDef hi2c1;

//---------------------------------------------------------------------------//
// User Functions
//---------------------------------------------------------------------------//

// IP 주소를 STM32L0 내부 Data EEPROM에 기록
void Save_IP_To_EEPROM(uint8_t* new_ip)
{
  uint8_t new_gw[4] = { new_ip[0], new_ip[1], new_ip[2], 1};
  
  HAL_FLASHEx_DATAEEPROM_Unlock();
  
  for (int i = 0; i < 4; i++) 
  {
    HAL_FLASHEx_DATAEEPROM_Program(
        FLASH_TYPEPROGRAMDATA_BYTE,
        EEPROM_IP_ADDR + i,
        new_ip[i]
    );
  }
  
  for (int i = 0; i < 4; i++) {
    HAL_FLASHEx_DATAEEPROM_Program(
        FLASH_TYPEPROGRAMDATA_BYTE,
        EEPROM_GW_ADDR + i,
        new_gw[i]
    );
  }
  HAL_FLASHEx_DATAEEPROM_Lock();
}

// UDP 기반 보드 탐색 및 IP 설정 서버
void UDP_Config_Server(void)
{
  uint8_t rx_buf[128];
  uint8_t tx_buf[128];
  uint8_t dest_ip[4];
  uint16_t dest_port;

  // 소켓 0번(SOCKET_NUM)의 상태 확인
  switch(getSn_SR(SOCKET_NUM))
  {
    case SOCK_CLOSED:
      // 소켓이 닫혀있으면 UDP 모드로 개방
      socket(SOCKET_NUM, Sn_MR_UDP, TARGET_PORT, 0);
      printf("[UDP] Config Server Started on Port %d\r\n", TARGET_PORT);
      break;

    case SOCK_UDP:
      // 수신된 데이터가 있는지 확인
      if (getSn_RX_RSR(SOCKET_NUM) > 0)
      {
        int32_t len = recvfrom(SOCKET_NUM, rx_buf, sizeof(rx_buf)-1, dest_ip, &dest_port);
        
        if (len > 0)
        {
          rx_buf[len] = '\0'; // 문자열 처리를 위해 NULL 추가

          // strstr buffer parsing - CMD:DISCOVER
          if (strstr((char*)rx_buf, "CMD:DISCOVER") != NULL)
          {
            uint8_t mac[6]; getSHAR(mac);
            uint8_t ip[4];  getSIPR(ip);

            sprintf((char*)tx_buf, "ACK:DISCOVER,MAC:%02X:%02X:%02X:%02X:%02X:%02X,IP:%d.%d.%d.%d,VER:%s",
                    mac[0], mac[1], mac[2], mac[3], mac[4], mac[5],
                    ip[0], ip[1], ip[2], ip[3], FW_VERSION);
            
            sendto(SOCKET_NUM, tx_buf, strlen((char*)tx_buf), dest_ip, dest_port);
            
            printf("[UDP] DISCOVER requested...\r\n");
          }
          
          // strstr buffer parsing - CMD:SET_IP
          else if (strstr((char*)rx_buf, "CMD:SET_IP,") != NULL)
          {
            // "CMD:SET_IP," 문자열이 시작하는 위치의 포인터를 찾음
            char* ip_start = strstr((char*)rx_buf, "CMD:SET_IP,") + 11;
            
            int ip0, ip1, ip2, ip3;
            if (sscanf(ip_start, "%d.%d.%d.%d", &ip0, &ip1, &ip2, &ip3) == 4)
            {
              uint8_t new_ip[4] = {(uint8_t)ip0, (uint8_t)ip1, (uint8_t)ip2, (uint8_t)ip3};

              sprintf((char*)tx_buf, "ACK:SET_IP_OK");
              sendto(SOCKET_NUM, tx_buf, strlen((char*)tx_buf), dest_ip, dest_port);
              
              printf("[UDP] Saving to EEPROM and Rebooting...\r\n");

              HAL_Delay(100); 
              Save_IP_To_EEPROM(new_ip);
              NVIC_SystemReset();
            }
          }
        }
      }
      break;
  }
}