// LabWatch: bounded outbound HTTPS health reports and audited owner commands.
package main

import (
 "bytes"
 "context"
 "crypto/rand"
 "encoding/hex"
 "encoding/json"
 "errors"
 "fmt"
 "os"
 "path/filepath"
 "regexp"
)

const server = "https://labwatch-production.up.railway.app"
const version = "0.9.2"
const trailer = "\nLABWATCH-PAIR-V1:"
const validCache = "LabWatch healthy cache v1\n"

var pairID = regexp.MustCompile("^LW-[A-Za-z0-9_-]{32}$")
var tokenID = regexp.MustCompile("^[A-Za-z0-9_-]{40,100}$")
var deviceID = regexp.MustCompile("^[A-Z0-9][A-Z0-9_-]{0,31}$")
var actionID = regexp.MustCompile("^[a-f0-9]{32}$")
var conflict = errors.New("Конфликт. Проверьте время Windows, выдачу или активное исправление.")
var revoked = errors.New("Доступ отозван. Создайте новый установщик в кабинете.")
const maxReply = 65536
type transport func(context.Context,string,string,[]byte,string)(int,[]byte,error)
var requestBytes transport = platformRequest

type Config struct {
 Device string `json:"device"`
 Token string `json:"token"`
 Repair bool `json:"remediation_enabled"`
}
type Job struct { ID string; Action string }
type Command struct { ID string `json:"id"`; Text string `json:"text"` }
type Reply struct {
 Edition *ticket
 Lesson string `json:"lesson,omitempty"`
 Paused bool
 Job *Job
 Diagnostic string `json:"diagnostic_id"`
 Command *Command `json:"command,omitempty"`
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
func httpFailure(status int)error{
 switch status {
 case 200:return nil
 case 401,403:return revoked
 case 409:return conflict
 case 410:return errors.New("Код уже использован или истёк. В «Агенты → Управление» выберите «Подключить заново» и скачайте новый файл.")
 case 407:return errors.New("HTTP 407. Прокси требует входа. Обратитесь к администратору сети.")
 case 429:return errors.New("HTTP 429. Слишком много запросов. Повторите проверку позже.")
 }
 if status>=300&&status<400{return fmt.Errorf("HTTP %d. Получено перенаправление. Проверьте вход в сеть в браузере.",status)}
 return fmt.Errorf("Сервер вернул HTTP %d",status)
}
func readJSON(status int,raw []byte,dest any)error{
 if err:=httpFailure(status);err!=nil{return err}
 if len(raw)>maxReply||len(raw)==0||json.Unmarshal(raw,dest)!=nil{
  return errors.New("Вместо ответа LabWatch получены другие данные. Проверьте доступ к "+server+"/health в браузере.")
 }
 return nil
}
// A public read-only check, independent of the one-use enrollment code.
func checkServer(ctx context.Context)(string,error){
 status,raw,err:=requestBytes(ctx,"GET",server+"/health",nil,"")
 if err!=nil{return "",err}
 if status==401||status==403{return "",fmt.Errorf("HTTP %d. Нет доступа к странице проверки LabWatch. Обратитесь к IT.",status)}
 var health struct{OK bool; Version string}
 if err=readJSON(status,raw,&health);err!=nil{return "",err}
 if !health.OK || !regexp.MustCompile("^[0-9]{1,3}[.][0-9]{1,3}[.][0-9]{1,3}$").MatchString(health.Version){
  return "",errors.New("Сервер не подтвердил готовность LabWatch. Проверьте "+server+"/health.")
 }
 return health.Version,nil
}
func send(ctx context.Context,url string,body any,token string,dest any)error{
 data,err:=json.Marshal(body); if err!=nil{return err}
 status,raw,err:=requestBytes(ctx,"POST",url,data,token)
 if err!=nil{return err}
 return readJSON(status,raw,dest)
}
// Only report the step and numeric Windows code. Never show request data or headers.
func networkFailure(step string,code uint32)error{
 reason:="Не удалось выполнить запрос. Сообщите IT этап и номер ошибки."
 switch code{
 case 12007:reason="Windows не нашла адрес сервера (DNS). Проверьте подключение и обратитесь к администратору сети."
 case 12002:reason="Время ожидания истекло. Проверьте доступ к сайту на этом ПК."
 case 12029,12030,12032:reason="Не удалось установить или сохранить HTTPS-соединение. Проверьте доступ к сайту через сеть школы."
 case 12037:reason="Срок действия сертификата не соответствует дате. Проверьте дату и время Windows."
 case 12038,12045,12057,12170,12175,12179,12157:reason="Windows не подтвердила защищённое соединение (TLS). Проверьте дату и время. Покажите код ошибки администратору."
 case 12178,12180,12166,12177,12015:reason="Проблема с настройкой прокси Windows. Покажите код администратору сети."
 case 5:reason="Windows отказала в доступе. Покажите это сообщение администратору."
 }
 return fmt.Errorf("%s · WinHTTP %d. %s",step,code,reason)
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

