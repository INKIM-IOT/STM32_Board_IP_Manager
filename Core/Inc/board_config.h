#ifndef BOARD_CONFIG_H
#define BOARD_CONFIG_H

//---------------------------------------------------------------------------//
//                      LOCAL BOARD CONFIGURATION                            //
//---------------------------------------------------------------------------//
#define BOARD_MAC_ADDRESS       {0xaa, 0xbb, 0xcc, 0xdd, 0xee, 0xff}
#define BOARD_IP_ADDRESS        {192, 168, 1, 100}
#define BOARD_SN_MASK           {255, 255, 255, 0}
#define BOARD_GW_ADDRESS        {192, 168, 1, 1}
#define BOARD_DNS_ADDRESS       {8, 8, 8, 8}

//---------------------------------------------------------------------------//
//                     UDP Broadcast CONFIGURATION                           //
//---------------------------------------------------------------------------//
#define TARGET_PORT     5000
#define SOCKET_NUM      0
#define FW_VERSION      "1.0"

#endif /* BOARD_CONFIG_H */