#include <buddy_ota.hpp>
#include <cassert>
#include <cstring>
int main(){
  buddy::OtaManifest m;m.sequence=1;m.size=1024;
  strcpy(m.version,"0.7.0");memset(m.sha256,'a',64);memset(m.mac,'b',64);
  assert(buddy::validManifest(m,0,0x1f0000));assert(!buddy::validManifest(m,1,0x1f0000));
  char text[300];assert(buddy::manifestPayload(m,text,sizeof(text)));
  assert(!strcmp(text,"buddy-ota-v1\nesp32-2424s012n-i\n1\n0.7.0\n1024\naaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"));
  m.size=0x1f0001;assert(!buddy::validManifest(m,0,0x1f0000));m.size=1024;
  m.version[0]='\n';assert(!buddy::validManifest(m,0,0x1f0000));strcpy(m.version,"0.7.0");
  m.sha256[0]='z';assert(!buddy::validManifest(m,0,0x1f0000));
  assert(!strcmp(buddy::bootOutcome(3,true,false,7),"failed"));
  assert(!strcmp(buddy::bootOutcome(2,true,false,7),"verified"));
  assert(!strcmp(buddy::bootOutcome(2,false,false,7),"rolled_back"));
  assert(!strcmp(buddy::bootOutcome(1,false,false,7),"failed"));
  assert(!strcmp(buddy::bootOutcome(1,true,true,7),"verifying"));
  unsigned char header[32]{};header[0]=0xe9;header[12]=5;assert(buddy::validImageHeader(header,32));
  header[12]=0;assert(!buddy::validImageHeader(header,32));assert(!buddy::validImageHeader(header,10));
}
