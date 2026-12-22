// ESP32 classic dual-core, Arduino-ESP32 3.x. Not ESP32-C3/S3.
#include <Arduino.h>
#include <Adafruit_PN532.h>
#include <Preferences.h>
#include <driver/gpio.h>
#include <math.h>
#include "Config.h"
#include "Logic.h"

PulseCore pulse;
portMUX_TYPE mux=portMUX_INITIALIZER_UNLOCKED;
hw_timer_t *clockTimer=nullptr;
Preferences prefs;
Adafruit_PN532 outer(cfg::SCK,cfg::MISO,cfg::MOSI,cfg::CS_OUTER);
Adafruit_PN532 inner(cfg::SCK,cfg::MISO,cfg::MOSI,cfg::CS_INNER);
struct ReadEvent {uint32_t at; uint8_t reader; bool ready; char uid[21]; bool sample=true;};
QueueHandle_t readQueue;
char tags[2][12][21] = {};
bool readers[2]={false,false};
uint32_t lastReader[2]={0,0},bootId,seq=0,lastPing=0;
enum Mode {IDLE,HOMING,MOVING,VERIFY,READY,JOGGING,FAULT};
Mode mode=IDLE;
const char *names[]={"IDLE","HOMING","MOVING","VERIFY","READY","JOGGING","FAULT"};
String faultReason="";
int homeStage=0, pendingOuter=-1, selectedOuter=-1, targetRealm=-1;
int enrollReader=-1,enrollSlot=-1;
uint32_t enrollAt=0, stateAt=0, homeAt=0,verifyAt=0,verifyFirst=0,verifyLast=0;
int verifyCount=0,verifyWrong=-1;
uint32_t readyLastGood=0;
bool verifyingHome=false;
StableTag stable;
TagPresence presence[2];
uint32_t nfcPolls[2]={0,0},nfcHits[2]={0,0},nfcMisses[2]={0,0};
uint32_t statsAt=0;
float speedNow=cfg::START_SPEED, speedLimit=cfg::MAX_SPEED;
uint32_t rampAt=0;

int optoInputLevel(bool outputOn) {return outputOn ? (cfg::OPTO_INPUT_ACTIVE_LOW?LOW:HIGH) : (cfg::OPTO_INPUT_ACTIVE_LOW?HIGH:LOW);}
void ARDUINO_ISR_ATTR timerTick() {
  portENTER_CRITICAL_ISR(&mux);
  bool stop=gpio_get_level((gpio_num_t)cfg::STOP)==0;
  bool alarm=cfg::ALARM_CONNECTED && (gpio_get_level((gpio_num_t)cfg::ALARM)==(cfg::ALARM_ACTIVE_LOW?0:1));
  pulse.tick(stop,alarm);
  gpio_set_level((gpio_num_t)cfg::STEP,pulse.active ? !cfg::OPTO_INPUT_ACTIVE_LOW : cfg::OPTO_INPUT_ACTIVE_LOW);
  // HS-04N sinks current when GPIO is HIGH. ENA current ON requests disable.
  // Verify disable behavior with the actual DM542J before unlocking mechanics.
  gpio_set_level((gpio_num_t)cfg::ENA,(!pulse.enabled) ? !cfg::OPTO_INPUT_ACTIVE_LOW : cfg::OPTO_INPUT_ACTIVE_LOW);
  portEXIT_CRITICAL_ISR(&mux);
}
PulseCore snapshot(){portENTER_CRITICAL(&mux);auto p=pulse;portEXIT_CRITICAL(&mux);return p;}
void emit(const char *event,const String &fields="") {
  Serial.printf("{\"v\":2,\"boot\":%lu,\"seq\":%lu,\"event\":\"%s\"%s}\n",
    (unsigned long)bootId,(unsigned long)++seq,event,fields.c_str());
}
void status(){
  auto p=snapshot();
  String x=",\"mode\":\""+String(names[mode])+"\",\"fault\":\""+faultReason+"\",\"position\":"+String(p.position);
  x+=",\"selected\":"+String(selectedOuter)+",\"target\":"+String(targetRealm);
  x+=",\"outerReady\":"+String(readers[0]?"true":"false")+",\"innerReady\":"+String(readers[1]?"true":"false");
  x+=",\"homingMethod\":\"manual\",\"home\":"+String(digitalRead(cfg::HOME)==LOW?"true":"false")+",\"stop\":"+String(digitalRead(cfg::STOP)==LOW?"true":"false");
  x+=",\"interfaceConfirmed\":"+String(cfg::INTERFACE_CONFIRMED?"true":"false")+",\"mechanicsConfirmed\":"+String(cfg::MECHANICS_CONFIRMED?"true":"false");
  x+=",\"interfaceProfile\":\""+String(cfg::INTERFACE_PROFILE)+"\",\"stepActiveUs\":"+String(cfg::TICK_US*cfg::PULSE_TICKS);
  emit("STATUS",x);
}
void halt(){portENTER_CRITICAL(&mux);pulse.halt();portEXIT_CRITICAL(&mux);}
void fail(const char *why){
  halt();mode=FAULT;faultReason=why;pendingOuter=-1;selectedOuter=-1;targetRealm=-1;
  stable=StableTag();enrollReader=-1;emit("FAULT",",\"code\":\""+String(why)+"\"");status();
}
void clearTrip(){portENTER_CRITICAL(&mux);pulse.tripped=false;pulse.heartbeatAge=0;portEXIT_CRITICAL(&mux);}
void moveRelative(int delta,float limit){
  digitalWrite(cfg::DIR,(delta>=0)==cfg::DIR_POSITIVE_GPIO_HIGH?HIGH:LOW);
  speedNow=cfg::START_SPEED;speedLimit=limit;rampAt=millis();
  portENTER_CRITICAL(&mux);pulse.begin(delta,(int)ceilf(10000.0f/speedNow));portEXIT_CRITICAL(&mux);
  stateAt=millis();
}
int known(int reader,const char *uid){
  if(!uid[0])return -1;
  for(int i=0;i<(reader==0?12:6);i++)if(tags[reader][i][0] && strcmp(tags[reader][i],uid)==0)return i;
  return -1;
}
bool allInner(){for(int i=0;i<6;i++)if(!tags[1][i][0])return false;return true;}
void beginVerify(bool homing){
  mode=VERIFY;verifyingHome=homing;verifyAt=millis();verifyFirst=verifyLast=0;verifyCount=0;verifyWrong=-1;
}
void selectOuter(int id){
  selectedOuter=id;targetRealm=realmFor(id);pendingOuter=-1;
  emit("SELECT",",\"outer\":"+String(id)+",\"realm\":\""+String(char('A'+targetRealm))+"\",\"media\":"+String(id));
  int d=nearestDelta(snapshot().position,targetRealm);
  if(d){moveRelative(d,cfg::MAX_SPEED);mode=MOVING;}else beginVerify(false);
}
void home(){
  if(!cfg::INTERFACE_CONFIRMED || !cfg::MECHANICS_CONFIRMED){emit("NOTICE",",\"code\":\"CONFIG_LOCKED\"");return;}
  if(!readers[0] || !readers[1] || !allInner()){emit("NOTICE",",\"code\":\"NEED_TWO_READERS_AND_SIX_INNER_TAGS\"");return;}
  if(digitalRead(cfg::STOP)==LOW){emit("NOTICE",",\"code\":\"RELEASE_STOP\"");return;}
  if(mode!=IDLE && mode!=READY && mode!=FAULT){emit("NOTICE",",\"code\":\"BUSY\"");return;}
  clearTrip();faultReason="";enrollReader=-1;pendingOuter=selectedOuter=-1;stable=StableTag();
  // Operator aligns A physically; HOME never emits movement pulses.
  halt();targetRealm=0;beginVerify(true);
  status();
}
void nfcTask(void*) {
  Adafruit_PN532 *devs[2]={&outer,&inner}; bool ok[2]={false,false};
  for(int i=0;i<2;i++){
    devs[i]->begin();
    ok[i]=devs[i]->getFirmwareVersion()!=0;
    if(ok[i])ok[i]=devs[i]->SAMConfig() && devs[i]->setPassiveActivationRetries(0x00);
    ReadEvent e={millis(),(uint8_t)i,ok[i],{0},false};xQueueSend(readQueue,&e,0);
  }
  uint32_t health[2]={0,0};
  for(;;){
    for(int i=0;i<2;i++){
      // One task owns both readers: shared library buffer and SPI pins never used concurrently.
      if(millis()-health[i]>2000){
        bool wasOk=ok[i];
        ok[i]=devs[i]->getFirmwareVersion()!=0;
        if(ok[i] && !wasOk)ok[i]=devs[i]->SAMConfig() && devs[i]->setPassiveActivationRetries(0x00);
        health[i]=millis();
      }
      ReadEvent e={millis(),(uint8_t)i,ok[i],{0}};
      if(ok[i]){
        uint8_t uid[10]={0},n=0;
        bool got=devs[i]->readPassiveTargetID(PN532_MIFARE_ISO14443A,uid,&n,cfg::NFC_READ_TIMEOUT_MS);
        e.at=millis();
        if(got && n>0 && n<=10)for(int j=0;j<n;j++)snprintf(e.uid+2*j,3,"%02X",uid[j]);
      }
      else e.sample=false;
      xQueueSend(readQueue,&e,0);vTaskDelay(pdMS_TO_TICKS(cfg::NFC_POLL_PAUSE_MS));
    }
  }
}
void handleRead(const ReadEvent &e){
  if(e.reader>1 || millis()-e.at>cfg::TAG_GAP_MS)return;
  int r=e.reader;readers[r]=e.ready;lastReader[r]=e.at;int id=e.ready?known(r,e.uid):-1;
  if(e.sample && e.ready){++nfcPolls[r];if(e.uid[0])++nfcHits[r];else ++nfcMisses[r];}
  if(presence[r].observe(e.uid,e.ready,e.at)){
    emit("TAG",",\"reader\":"+String(r)+",\"uid\":\""+String(presence[r].uid)+"\",\"slot\":"+String(known(r,presence[r].uid)+1));
  }
  if(!e.sample)return;
  if(enrollReader==r && e.ready && e.uid[0] && (int32_t)(e.at-enrollAt)>=0){
    // Unique across both readers; prevents cross-reading another layer's known tag.
    bool duplicate=false;
    for(int a=0;a<2;a++)for(int b=0;b<(a==0?12:6);b++)
      if((a!=r || b!=enrollSlot) && !strcmp(tags[a][b],e.uid))duplicate=true;
    if(duplicate){emit("NOTICE",",\"code\":\"DUPLICATE_UID\"");enrollReader=-1;return;}
    strcpy(tags[r][enrollSlot],e.uid);char key[16];snprintf(key,sizeof(key),"%c%d",r?'i':'o',enrollSlot);
    prefs.putString(key,e.uid);emit("ENROLLED",",\"reader\":"+String(r)+",\"slot\":"+String(enrollSlot+1)+",\"uid\":\""+String(e.uid)+"\"");
    enrollReader=-1;return;
  }
  if(r==0 && (mode==READY || mode==MOVING || mode==VERIFY)){
    // A real unregistered card breaks continuity immediately; a missed poll does not.
    if(e.ready && e.uid[0] && id<0){stable.candidate=-1;pendingOuter=-1;}
    int choice=stable.observe(id<0?-1:id+1,e.at);
    if(choice>0){
      // Current bounded move completes first; latest stable choice wins, never abruptly reverse.
      if(mode==READY)selectOuter(choice);else pendingOuter=choice;
    }
  }
  if(r==1 && mode==VERIFY && (int32_t)(e.at-verifyAt)>=150){
    if(id==targetRealm){
      if(!verifyCount || e.at-verifyLast>cfg::TAG_GAP_MS){verifyCount=0;verifyFirst=e.at;}
      verifyLast=e.at;++verifyCount;
      if(verifyCount>=2 && e.at-verifyFirst>=250){
        // Rebase modulo one output revolution to avoid signed position overflow over long use.
        portENTER_CRITICAL(&mux);pulse.position=verifyingHome?0:normalized(pulse.position);portEXIT_CRITICAL(&mux);
        mode=READY;
        readyLastGood=e.at;
        emit(verifyingHome?"HOME_DONE":"MOVE_DONE",",\"realm\":\""+String(char('A'+targetRealm))+"\",\"verified\":true");
        if(verifyingHome){stable=StableTag();pendingOuter=-1;}
        status();
      }
    }else if((e.ready && e.uid[0]) || !e.ready || (verifyCount && e.at-verifyLast>cfg::TAG_GAP_MS)){
      verifyCount=0;if(id>=0)verifyWrong=id;
    }
  }
  if(r==1 && mode==READY && id==targetRealm)readyLastGood=e.at;
}
void nfcStats(){
  for(int r=0;r<2;r++){
    emit("NFC_STATS",",\"reader\":"+String(r)+",\"ready\":"+String(readers[r]?"true":"false")+
      ",\"polls\":"+String((unsigned)nfcPolls[r])+",\"hits\":"+String((unsigned)nfcHits[r])+
      ",\"misses\":"+String((unsigned)nfcMisses[r])+",\"age_ms\":"+
      String(presence[r].uid[0]?(int)(millis()-presence[r].lastSeen):-1));
  }
}
void command(String cmd){
  cmd.trim();cmd.toUpperCase();
  if(cmd=="PING"){lastPing=millis();return;}
  if(cmd=="STATUS"){status();return;}
  if(cmd=="NFCSTATS"){nfcStats();return;}
  if(cmd=="STOP"){fail("USER_STOP");return;}
  if(cmd=="RESET"){
    if(mode!=FAULT){emit("NOTICE",",\"code\":\"RESET_ONLY_IN_FAULT\"");return;}
    if(digitalRead(cfg::STOP)==LOW){emit("NOTICE",",\"code\":\"RELEASE_STOP\"");return;}
    clearTrip();faultReason="";mode=IDLE;status();return;
  }
  if(cmd=="HOME"){home();return;}
  if(cmd=="CANCEL"){enrollReader=-1;return;}
  if(cmd=="TAGS"){
    for(int r=0;r<2;r++)for(int s=0;s<(r==0?12:6);s++){
      emit("TAG_SAVED",",\"reader\":"+String(r)+",\"slot\":"+String(s+1)+",\"uid\":\""+String(tags[r][s])+"\"");}
    return;
  }
  if(cmd.startsWith("ENROLL ")){
    int r=-1,s=-1;char layer[8]={0},slot[8]={0},extra[8]={0};
    if(sscanf(cmd.c_str(),"ENROLL %7s %7s %7s",layer,slot,extra)!=2){emit("NOTICE",",\"code\":\"BAD_ENROLL\"");return;}
    if(!strcmp(layer,"OUTER")){r=0;char *end;long n=strtol(slot,&end,10);if(!*end && n>=1 && n<=12)s=n-1;}
    if(!strcmp(layer,"INNER") && strlen(slot)==1 && slot[0]>='A' && slot[0]<='F'){r=1;s=slot[0]-'A';}
    if(r<0 || s<0 || (mode!=IDLE && mode!=FAULT)){emit("NOTICE",",\"code\":\"ENROLL_NEEDS_IDLE_VALID_SLOT\"");return;}
    enrollReader=r;enrollSlot=s;enrollAt=millis();emit("NOTICE",",\"code\":\"PRESENT_TAG_WITHIN_20S\"");return;
  }
  if(cmd.startsWith("JOG ")){
    char *end;long n=strtol(cmd.c_str()+4,&end,10);
    if(*end || !n || labs(n)>3200 || !cfg::INTERFACE_CONFIRMED || mode!=IDLE || digitalRead(cfg::STOP)==LOW){emit("NOTICE",",\"code\":\"JOG_LOCKED_OR_INVALID\"");return;}
    clearTrip();enrollReader=-1;moveRelative(n,cfg::JOG_SPEED);mode=JOGGING;status();return;
  }
  emit("NOTICE",",\"code\":\"UNKNOWN_COMMAND\"");
}
void setup(){
  Serial.begin(115200);bootId=esp_random();
  pinMode(cfg::STOP,INPUT_PULLUP);pinMode(cfg::HOME,INPUT_PULLUP);
  if(cfg::ALARM_CONNECTED)pinMode(cfg::ALARM,INPUT); // GPIO34 has no internal pull-up
  digitalWrite(cfg::STEP,optoInputLevel(false));pinMode(cfg::STEP,OUTPUT);
  digitalWrite(cfg::ENA,optoInputLevel(true));pinMode(cfg::ENA,OUTPUT);
  digitalWrite(cfg::DIR,optoInputLevel(false));pinMode(cfg::DIR,OUTPUT);
  pinMode(cfg::CS_OUTER,OUTPUT);digitalWrite(cfg::CS_OUTER,HIGH);
  pinMode(cfg::CS_INNER,OUTPUT);digitalWrite(cfg::CS_INNER,HIGH);
  prefs.begin("wheel-v2",false);
  for(int r=0;r<2;r++)for(int s=0;s<(r==0?12:6);s++){
    char k[16];snprintf(k,sizeof(k),"%c%d",r?'i':'o',s);prefs.getString(k,"").toCharArray(tags[r][s],21);
  }
  readQueue=xQueueCreate(24,sizeof(ReadEvent));
  if(!readQueue){fail("QUEUE_INIT");return;}
  clockTimer=timerBegin(1000000);
  if(!clockTimer){fail("TIMER_INIT");return;}
  timerAttachInterrupt(clockTimer,&timerTick);timerAlarm(clockTimer,cfg::TICK_US,true,0);
  if(xTaskCreatePinnedToCore(nfcTask,"nfc",8192,nullptr,1,nullptr,0)!=pdPASS){fail("NFC_TASK_INIT");return;}
  emit("BOOT",",\"firmware\":\"2.1.2-manual-home\"");status();
}
void loop(){
  portENTER_CRITICAL(&mux);pulse.heartbeatAge=0;portEXIT_CRITICAL(&mux);
  if(snapshot().tripped && mode!=FAULT)fail("BUTTON_ALARM_OR_CONTROL_STALL");
  static char line[96];static unsigned used=0;static bool overflow=false;
  for(int n=0;n<64 && Serial.available();n++){
    char c=Serial.read();
    if(c=='\n'){
      if(overflow)emit("NOTICE",",\"code\":\"LINE_TOO_LONG\"");
      else {line[used]=0;command(String(line));}
      used=0;overflow=false;
    }else if(c!='\r'){if(used<sizeof(line)-1)line[used++]=c;else overflow=true;}
  }
  if(readQueue){ReadEvent e;while(xQueueReceive(readQueue,&e,0)==pdTRUE)handleRead(e);}
  uint32_t now=millis();
  // Silence from a stalled task must also expire the display cache.
  for(int r=0;r<2;r++)if(presence[r].observe("",readers[r],now))
    emit("TAG",",\"reader\":"+String(r)+",\"uid\":\"\",\"slot\":0");
  if(now-statsAt>=cfg::NFC_STATS_MS){statsAt=now;nfcStats();}
  bool operating=mode==HOMING || mode==MOVING || mode==VERIFY || mode==READY || mode==JOGGING;
  if(operating && (!lastPing || now-lastPing>cfg::LINK_MS)){fail("PC_LINK_LOST");return;}
  if(operating && mode!=JOGGING){
    if(!readers[0] || !readers[1] || now-lastReader[0]>cfg::NFC_WATCHDOG_MS || now-lastReader[1]>cfg::NFC_WATCHDOG_MS){fail("NFC_OFFLINE");return;}
  }
  if(enrollReader>=0 && now-enrollAt>20000){enrollReader=-1;emit("NOTICE",",\"code\":\"ENROLL_TIMEOUT\"");}
  auto p=snapshot();
  if(p.busy() && now-rampAt>=10){
    float dt=fminf((now-rampAt)/1000.0f,0.05f);rampAt=now;
    float desired=fminf(speedLimit,sqrtf(2*cfg::ACCEL*p.remaining));
    desired=fmaxf(cfg::START_SPEED,desired);
    if(speedNow<desired)speedNow=fminf(desired,speedNow+cfg::ACCEL*dt);
    else speedNow=fmaxf(desired,speedNow-cfg::ACCEL*dt);
    int ticks=(int)ceilf(10000.0f/speedNow);
    portENTER_CRITICAL(&mux);pulse.period=max(ticks,cfg::PULSE_TICKS*2);portEXIT_CRITICAL(&mux);
  }
  if(mode==MOVING){
    if(now-stateAt>cfg::MOVE_TIMEOUT_MS)fail("MOVE_TIMEOUT");
    else if(!p.busy())beginVerify(false);
  }else if(mode==VERIFY && now-verifyAt>cfg::VERIFY_MS){fail(verifyWrong>=0?"INNER_WRONG_SECTOR":"INNER_TAG_MISSING");}
  else if(mode==JOGGING && !p.busy()){halt();mode=IDLE;emit("JOG_DONE");status();}
  if(mode==READY && now-readyLastGood>cfg::VERIFY_MS){fail("INNER_POSITION_LOST");return;}
  if(mode==READY && pendingOuter>0){int id=pendingOuter;selectOuter(id);}
  delay(1);
}
