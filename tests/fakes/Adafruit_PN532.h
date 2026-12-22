#pragma once
#include <stdint.h>
#define PN532_MIFARE_ISO14443A 0
class Adafruit_PN532 {
public:
  Adafruit_PN532(int,int,int,int){}
  void begin(){} uint32_t getFirmwareVersion(){return 1;}
  bool SAMConfig(){return true;} bool setPassiveActivationRetries(int){return true;}
  bool readPassiveTargetID(int,uint8_t*,uint8_t*,int){return false;}
};
