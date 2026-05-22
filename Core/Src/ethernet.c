#include "ethernet.h"
#include "board_config.h"

extern SPI_HandleTypeDef hspi1;

#define EEPROM_IP_ADDR 0x08080000
#define EEPROM_GW_ADDR 0x08080004

//---------------------------------------------------------------------------//
//                               W5500 SPI Callbacks                         //
//---------------------------------------------------------------------------//

// CS Select
void CS_Select(void) {
    HAL_GPIO_WritePin(W5500_CS_GPIO_Port, W5500_CS_Pin, GPIO_PIN_RESET);
}

// CS Deselect
void CS_Deselect(void) {
    HAL_GPIO_WritePin(W5500_CS_GPIO_Port, W5500_CS_Pin, GPIO_PIN_SET);
}

// 1바이트 읽기
uint8_t SPI_ReadByte(void) {
    uint8_t rb;
    uint8_t wb = 0xFF;
    HAL_SPI_TransmitReceive(&hspi1, &wb, &rb, 1, 10); 
    return rb;
}

// 1바이트 쓰기
void SPI_WriteByte(uint8_t wb) {
    HAL_SPI_Transmit(&hspi1, &wb, 1, 10);
}

//---------------------------------------------------------------------------//
//                            Ethernet Initialization                        //
//---------------------------------------------------------------------------//

void Ethernet_Init(void)
{
  
    // EEPROM 초기화 - 초기 1회 실행
    /*HAL_FLASHEx_DATAEEPROM_Unlock();
    HAL_FLASHEx_DATAEEPROM_Program(FLASH_TYPEPROGRAMDATA_WORD, EEPROM_IP_ADDR, 0xFFFFFFFF);
    HAL_FLASHEx_DATAEEPROM_Program(FLASH_TYPEPROGRAMDATA_WORD, EEPROM_GW_ADDR, 0xFFFFFFFF);
    HAL_FLASHEx_DATAEEPROM_Lock();*/
  
    // 기본 네트워크 정보 로드 (board_config.h 기반)
    wiz_NetInfo gWIZNETINFO = {
        .mac = BOARD_MAC_ADDRESS,
        .ip  = BOARD_IP_ADDRESS,
        .sn  = BOARD_SN_MASK,
        .gw  = BOARD_GW_ADDRESS,
        .dns = BOARD_DNS_ADDRESS,
        .dhcp = NETINFO_STATIC
    };

    // EEPROM에서 바이트 단위로 4개 읽기
    uint8_t b0 = *(__IO uint8_t*)(EEPROM_IP_ADDR + 0);
    uint8_t b1 = *(__IO uint8_t*)(EEPROM_IP_ADDR + 1);
    uint8_t b2 = *(__IO uint8_t*)(EEPROM_IP_ADDR + 2);
    uint8_t b3 = *(__IO uint8_t*)(EEPROM_IP_ADDR + 3);

    // 4바이트 모두 0xFF면 저장된 적 없음 (Erase 상태)
    if (b0 != 0xFF || b1 != 0xFF || b2 != 0xFF || b3 != 0xFF)
    {
      // IP 복원
      gWIZNETINFO.ip[0] = b0;
      gWIZNETINFO.ip[1] = b1;
      gWIZNETINFO.ip[2] = b2;
      gWIZNETINFO.ip[3] = b3;
      
      // GW 복원
      gWIZNETINFO.gw[0] = *(__IO uint8_t*)(EEPROM_GW_ADDR + 0);
      gWIZNETINFO.gw[1] = *(__IO uint8_t*)(EEPROM_GW_ADDR + 1);
      gWIZNETINFO.gw[2] = *(__IO uint8_t*)(EEPROM_GW_ADDR + 2);
      gWIZNETINFO.gw[3] = *(__IO uint8_t*)(EEPROM_GW_ADDR + 3);
      
      printf("[INIT] Saved IP: %d.%d.%d.%d  GW: %d.%d.%d.%d\r\n",
            b0, b1, b2, b3,
            gWIZNETINFO.gw[0], gWIZNETINFO.gw[1],
            gWIZNETINFO.gw[2], gWIZNETINFO.gw[3]);
    }
    else
    {
        printf("[INIT] No saved IP. Using default IP: 192.168.1.100\r\n");
    }

    // W5500 하드웨어 초기화
    reg_wizchip_cs_cbfunc(CS_Select, CS_Deselect);
    reg_wizchip_spi_cbfunc(SPI_ReadByte, SPI_WriteByte);
    
    uint8_t memsize[2][8] = {{2,2,2,2,2,2,2,2},{2,2,2,2,2,2,2,2}};
    if(ctlwizchip(CW_INIT_WIZCHIP, (void*)memsize) == -1) {
        NVIC_SystemReset(); // 실패 시 재부팅
    }

    // 최종 결정된 네트워크 정보를 W5500에 입력
    ctlnetwork(CN_SET_NETINFO, (void*)&gWIZNETINFO);
}