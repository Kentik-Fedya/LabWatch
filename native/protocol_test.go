package main
import("testing"; "runtime"; "errors"; "strings"; "bytes"; "net/http"; "net/http/httptest"; "context"; "encoding/json")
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
 if runtime.GOOS=="windows"{t.Skip("The Windows client only accepts the fixed production HTTPS origin")}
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

func TestPublicHealthNeverSendsPairingCredentials(t *testing.T){
 old:=requestBytes;defer func(){requestBytes=old}()
 calls:=0
 requestBytes=func(_ context.Context,m,u string,b []byte,token string)(int,[]byte,error){
  calls++
  if m!="GET"||u!=server+"/health"||len(b)!=0||token!=""{t.Fatal("public health check must never activate the laptop")}
  return 200,[]byte("{\"ok\":true,\"version\":\"0.8.1\"}"),nil
 }
 if v,err:=checkServer(context.Background());err!=nil||v!="0.8.1"||calls!=1{t.Fatal("check failed")}
}
func TestInvalidHealthDoesNotActivate(t *testing.T){
 old:=requestBytes;defer func(){requestBytes=old}()
 for _,test:=range []struct{status int;content string}{
  {200,"<html>sign in</html>"},{200,"{}"},{403,""},{302,""},{407,""},{502,""},
  {200,"{\"ok\":true,\"version\":\"invalid\"}"},{200,strings.Repeat("x",maxReply+1)},
 }{
  requestBytes=func(_ context.Context,m,u string,b []byte,token string)(int,[]byte,error){
   if m!="GET"||token!=""{t.Fatal("unexpected enrollment")}
   return test.status,[]byte(test.content),nil
  }
  if _,err:=checkServer(context.Background());err==nil||errors.Is(err,revoked){t.Fatal("unexpected status",test.status)}
 }
}
func TestNetworkDiagnosticsAndOneUseCodes(t *testing.T){
 old:=requestBytes;defer func(){requestBytes=old}()
 for code,part:=range map[uint32]string{12002:"ожидания",12007:"DNS",12175:"TLS",12037:"дат",12180:"прокси",12029:"HTTPS"}{
  if !strings.Contains(networkFailure("Сеть",code).Error(),part){t.Fatal(code)}
 }
 calls:=0
 requestBytes=func(_ context.Context,m,u string,b []byte,token string)(int,[]byte,error){
  calls++
  return 0,nil,networkFailure("Привязка",12002)
 }
 err:=send(context.Background(),server+"/api/enroll",map[string]string{"code":"do-not-echo"},"",&Config{})
 if calls!=1||err==nil||!strings.Contains(err.Error(),"12002")||strings.Contains(err.Error(),"do-not-echo"){t.Fatal("unsafe or unclear failure")}
 if !strings.Contains(httpFailure(410).Error(),"истёк")||httpFailure(401)!=revoked||httpFailure(409)!=conflict{t.Fatal("wrong API error")}
}
