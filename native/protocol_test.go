package main
import("testing"; "strings"; "bytes"; "net/http"; "net/http/httptest"; "context"; "encoding/json")
func TestPairing(t *testing.T){
 base:=[]byte("MZ-LabWatch");code:="LW-"+strings.Repeat("a",32)
 raw:=append(base,[]byte(trailer+code)...)
 img,got,err:=splitInstaller(raw)
 if err!=nil||got!=code||!bytes.Equal(img,base){t.Fatal("pairing trailer")}
 for _,invalid:=range [][]byte{nil,base,raw[:len(raw)-1],append(raw,'!')}{
  if _,_,err:=splitInstaller(invalid);err==nil{t.Fatal("invalid installer accepted")}
 }
}
func TestLocalRecovery(t *testing.T){
 dir:=t.TempDir(); c:=Config{}
 job:=&Job{ID:nonce(),Action:"rebuild_own_cache"}
 if c.repair(dir,job)||cacheOK(dir){t.Fatal("unauthorized recovery")}
 c.Repair=true
 if c.repair(dir,&Job{ID:nonce(),Action:"other"})||!c.repair(dir,job)||!cacheOK(dir){t.Fatal("invalid action or cache")}
}
func TestEnrollmentAndRedirect(t *testing.T){
 hits:=0
 h:=httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){
  hits++
  if r.URL.Path=="/redirect"{http.Redirect(w,r,"/other",307);return}
  if r.Header.Get("Authorization")!=""||r.Method!="POST"{t.Error("wrong enrollment")}
  json.NewEncoder(w).Encode(Config{Device:"QA-01",Token:strings.Repeat("t",43)})
 }));defer h.Close()
 var c Config
 ctx:=context.Background()
 if send(ctx,h.URL+"/enroll",struct{}{},"",&c)!=nil||!c.valid(){t.Fatal("enrollment failed")}
 if send(ctx,h.URL+"/redirect",struct{}{},"",&c)==nil||hits!=2{t.Fatal("redirect followed")}
}
