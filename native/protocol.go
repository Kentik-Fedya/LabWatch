// LabWatch: bounded outbound HTTPS health reports, no remote command interpreter.
package main

import (
 "bytes"
 "context"
 "crypto/rand"
 "encoding/hex"
 "encoding/json"
 "errors"
 "fmt"
 "io"
 "net/http"
 "os"
 "path/filepath"
 "regexp"
 "time"
)

const server = "https://labwatch-production.up.railway.app"
const version = "0.8.0"
const trailer = "\nLABWATCH-PAIR-V1:"
const validCache = "LabWatch healthy cache v1\n"

var pairID = regexp.MustCompile("^LW-[A-Za-z0-9_-]{32}$")
var tokenID = regexp.MustCompile("^[A-Za-z0-9_-]{40,100}$")
var deviceID = regexp.MustCompile("^[A-Z0-9][A-Z0-9_-]{0,31}$")
var actionID = regexp.MustCompile("^[a-f0-9]{32}$")
var conflict = errors.New("Конфликт. Проверьте время Windows, выдачу или активное исправление.")
var revoked = errors.New("Доступ отозван. Создайте новый установщик в кабинете.")
var client = &http.Client{Timeout: 10*time.Second, Transport:&http.Transport{Proxy:nil, TLSHandshakeTimeout:5*time.Second},
 CheckRedirect:func(*http.Request,[]*http.Request)error{return http.ErrUseLastResponse}}

type Config struct {
 Device string `json:"device"`
 Token string `json:"token"`
 Repair bool `json:"remediation_enabled"`
}
type Job struct { ID string; Action string }
type Reply struct {
 Paused bool
 Job *Job
 Diagnostic string `json:"diagnostic_id"`
}

func splitInstaller(raw []byte)([]byte,string,error){
 n:=len(raw)-len(trailer)-35
 if n<2 || !bytes.HasPrefix(raw,[]byte("MZ")) || string(raw[n:n+len(trailer)])!=trailer {
  return nil,"",errors.New("Скачайте индивидуальный файл для ПК в LabWatch.")
 }
 code:=string(raw[n+len(trailer):])
 if !pairID.MatchString(code){return nil,"",errors.New("Повреждён код установки.")}
 return raw[:n],code,nil
}
func nonce()string{
 var b [16]byte
 rand.Read(b[:])
 return hex.EncodeToString(b[:])
}
func send(ctx context.Context,url string,body any,token string,dest any)error{
 data,err:=json.Marshal(body); if err!=nil{return err}
 req,err:=http.NewRequestWithContext(ctx,"POST",url,bytes.NewReader(data));if err!=nil{return err}
 req.Header.Set("Content-Type","application/json")
 if token!=""{req.Header.Set("Authorization","Bearer "+token)}
 resp,err:=client.Do(req);if err!=nil{return errors.New("Сервер недоступен. Проверьте сеть и системное время.")}
 defer resp.Body.Close()
 switch resp.StatusCode{
 case 200:
 case 401,403:return revoked
 case 409:return conflict
 case 410:return errors.New("Код уже использован или истёк. Скачайте новый файл из карточки ПК.")
 default:return fmt.Errorf("Сервер вернул HTTP %d",resp.StatusCode)
 }
 raw,err:=io.ReadAll(io.LimitReader(resp.Body,65537)); if err!=nil ||len(raw)>65536{return errors.New("Некорректный ответ")}
 return json.Unmarshal(raw,dest)
}
func(c Config)valid()bool{return deviceID.MatchString(c.Device)&&tokenID.MatchString(c.Token)}
func(c Config)post(ctx context.Context,path string,body any,dest any)error{
 if !c.valid(){return revoked}
 return send(ctx,server+"/api/agent/"+c.Device+"/"+path,body,c.Token,dest)
}
func cacheOK(dir string)bool{
 path:=filepath.Join(dir,"health.txt")
 st,err:=os.Lstat(path)
 if err!=nil||!st.Mode().IsRegular()||st.Size()!=int64(len(validCache)){return false}
 b,err:=os.ReadFile(path)
 return err==nil&&string(b)==validCache
}
func rebuild(dir string)bool{
 name:=filepath.Join(dir,"health.txt")
 if st,err:=os.Lstat(name);err==nil&&!st.Mode().IsRegular(){return false}
 f,err:=os.CreateTemp(dir,".health-");if err!=nil{return false}
 defer os.Remove(f.Name())
 _,e:=f.WriteString(validCache);closed:=f.Close()
 return e==nil&&closed==nil&&os.Rename(f.Name(),name)==nil&&cacheOK(dir)
}
func(c Config)repair(dir string,j *Job)bool{
 return c.Repair && j!=nil && actionID.MatchString(j.ID) && j.Action=="rebuild_own_cache" && rebuild(dir)
}

