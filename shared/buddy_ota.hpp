#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
namespace buddy {
struct OtaManifest {uint32_t sequence=0,size=0;char version[32]{},sha256[65]{},mac[65]{};};
inline bool hex64(const char* s){if(strlen(s)!=64)return false;for(int i=0;i<64;i++)if(!((s[i]>='0'&&s[i]<='9')||(s[i]>='a'&&s[i]<='f')))return false;return true;}
inline bool validManifest(const OtaManifest& m,uint32_t last,uint32_t capacity){
  if(!m.sequence||m.sequence<=last||m.size<512||m.size>capacity||!hex64(m.sha256)||!hex64(m.mac)||!m.version[0])return false;
  for(const char* p=m.version;*p;p++)if(!((*p>='0'&&*p<='9')||(*p>='a'&&*p<='z')||(*p>='A'&&*p<='Z')||*p=='.'||*p=='_'||*p=='-'))return false;
  return true;
}
inline bool manifestPayload(const OtaManifest& m,char* out,size_t size){
  int n=snprintf(out,size,"buddy-ota-v1\nesp32-2424s012n-i\n%u\n%s\n%u\n%s",unsigned(m.sequence),m.version,unsigned(m.size),m.sha256);
  return n>0&&size_t(n)<size;
}
inline const char* bootOutcome(uint8_t stage,bool targetMatches,bool pending,uint32_t sequence){
  if(pending)return "verifying";
  if(stage==2)return targetMatches?"verified":"rolled_back";
  return sequence?"failed":"idle";
}
inline bool validImageHeader(const uint8_t* b,size_t n){return n>=32&&b[0]==0xe9&&b[12]==5&&b[13]==0;}
}
