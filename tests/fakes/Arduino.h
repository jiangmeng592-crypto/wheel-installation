#pragma once
#include <stdint.h>
#include <string>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <algorithm>
#include <cctype>
#include <cstdarg>
#define ARDUINO_ISR_ATTR
#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2
#define pdTRUE 1
#define pdPASS 1
#define pdMS_TO_TICKS(x) (x)
using portMUX_TYPE=int;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(x) ((void)0)
#define portEXIT_CRITICAL(x) ((void)0)
#define portENTER_CRITICAL_ISR(x) ((void)0)
#define portEXIT_CRITICAL_ISR(x) ((void)0)
using std::max;
inline uint32_t fakeMs=0;
inline int pins[40]={0};
inline uint32_t millis(){return fakeMs;}
inline void delay(int n){fakeMs+=n;}
inline void pinMode(int p,int m){if(m==INPUT_PULLUP)pins[p]=1;}
inline void digitalWrite(int p,int v){pins[p]=v;}
inline int digitalRead(int p){return pins[p];}
inline uint32_t esp_random(){return 123;}
class String {
  std::string s;
public:
  String(){} String(const char *v):s(v?v:""){} String(std::string v):s(v){}
  String(char c):s(1,c){} String(int n):s(std::to_string(n)){}
  String(unsigned n):s(std::to_string(n)){} String(long n):s(std::to_string(n)){}
  const char *c_str()const{return s.c_str();}
  void trim(){auto a=s.find_first_not_of(" \r\n\t");auto b=s.find_last_not_of(" \r\n\t");s=a==std::string::npos?"":s.substr(a,b-a+1);}
  void toUpperCase(){for(char &c:s)c=std::toupper((unsigned char)c);}
  bool startsWith(const char *v)const{return s.rfind(v,0)==0;}
  void toCharArray(char *p,int n)const{snprintf(p,n,"%s",s.c_str());}
  bool operator==(const char *v)const{return s==v;}
  String& operator+=(const String &v){s+=v.s;return *this;}
  friend String operator+(const String&a,const String&b){return String(a.s+b.s);}
};
struct SerialFake {
  std::string output;std::deque<char> input;
  void begin(int){} int available(){return input.size();}
  char read(){char c=input.front();input.pop_front();return c;}
  void printf(const char *fmt,...){char b[2048];va_list a;va_start(a,fmt);vsnprintf(b,sizeof(b),fmt,a);va_end(a);output+=b;}
};
inline SerialFake Serial;
struct hw_timer_t{};
inline hw_timer_t* timerBegin(int){static hw_timer_t t;return &t;}
inline void timerAttachInterrupt(hw_timer_t*,void(*)()){}
inline void timerAlarm(hw_timer_t*,int,bool,int){}
struct FakeQueue{size_t size;std::deque<std::string> data;};
using QueueHandle_t=FakeQueue*;
inline QueueHandle_t xQueueCreate(int,size_t n){return new FakeQueue{n,{}};}
inline int xQueueSend(QueueHandle_t q,const void *v,int){q->data.emplace_back((const char*)v,q->size);return 1;}
inline int xQueueReceive(QueueHandle_t q,void *v,int){if(q->data.empty())return 0;memcpy(v,q->data.front().data(),q->size);q->data.pop_front();return 1;}
inline int xTaskCreatePinnedToCore(void(*)(void*),const char*,int,void*,int,void*,int){return 1;}
inline void vTaskDelay(int){}
