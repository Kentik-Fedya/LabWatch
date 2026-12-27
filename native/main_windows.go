// Visible Windows service, installed and removed only by a local administrator.
package main
import(
 "context"
 "encoding/json"
 "errors"
 "fmt"
 "os"
 "path/filepath"
 "strings"
 "time"
 "unsafe"
 "golang.org/x/sys/windows"
 "golang.org/x/sys/windows/svc"
 "golang.org/x/sys/windows/svc/mgr"
)
const name="LabWatchHealth"
func protectedDir(path string,writable bool,trustee string)error{
 rights:="GRGX";if writable{rights="0x1301bf"}
 sd,err:=windows.SecurityDescriptorFromString("D:P(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)(A;OICI;"+rights+";;;"+trustee+")")
 if err!=nil{return err}
 var attrs windows.SecurityAttributes
 attrs.Length=uint32(unsafe.Sizeof(attrs)); attrs.SecurityDescriptor=sd
 p,err:=windows.UTF16PtrFromString(path);if err!=nil{return err}
 return windows.CreateDirectory(p,&attrs)
}
func plainDir(p string)bool{
 path,err:=windows.UTF16PtrFromString(p);if err!=nil{return false}
 attrs,err:=windows.GetFileAttributes(path)
 return err==nil&&attrs&windows.FILE_ATTRIBUTE_REPARSE_POINT==0&&attrs&windows.FILE_ATTRIBUTE_DIRECTORY!=0
}
// Remove only known LabWatch files. Leave unexpected entries for IT review.
func cleanup(root string)error{
 if !plainDir(root){return errors.New("Проверьте папку LabWatch с администратором.")}
 cache:=filepath.Join(root,"cache")
 if plainDir(cache){
  for _,p:=range []string{"accepted.txt","health.txt"}{os.Remove(filepath.Join(cache,p))}
  os.Remove(cache)
 }
 access:=filepath.Join(root,"access")
 if plainDir(access){os.Remove(filepath.Join(access,"device.json"));os.Remove(access)}
 for _,p:=range []string{"device.json","LabWatch.exe"}{os.Remove(filepath.Join(root,p))}
 return os.Remove(root)
}
func verifyConnection()error{
 fmt.Println("LabWatch",version,"· проверка",server+"/health")
 v,err:=checkServer(context.Background())
 if err!=nil{return fmt.Errorf("Проверка сети до активации: %w",err)}
 fmt.Println("LabWatch доступен. Сервер",v)
 return nil
}
func install(m *mgr.Mgr,root string)error{
 if _,err:=os.Lstat(root);!os.IsNotExist(err){return errors.New("Папка LabWatch уже существует. Проверьте status. Для повторной установки сначала выполните remove.")}
 if _,err:=os.Lstat(filepath.Join(filepath.Dir(root),"LabWatchAgent","agent-config.json"));!os.IsNotExist(err){return errors.New("Обнаружен агент v0.6. Сначала удалите старую задачу штатным установщиком.")}
 src,err:=os.Executable();if err!=nil{return err}
 file,err:=os.ReadFile(src);if err!=nil{return err}
 exe,code,err:=splitInstaller(file);if err!=nil{return err}
 if err=verifyConnection();err!=nil{return err}
 if err=protectedDir(root,false,"LS");err!=nil{return err}
 ok:=false
 defer func(){if !ok{cleanup(root)}}()
 target:=filepath.Join(root,"LabWatch.exe")
 if err=os.WriteFile(target,exe,0700);err!=nil{return err}
 s,err:=m.CreateService(name,target,mgr.Config{DisplayName:"LabWatch — диагностика ПК",StartType:mgr.StartAutomatic,
  SidType:windows.SERVICE_SID_TYPE_UNRESTRICTED,ServiceStartName:"NT AUTHORITY\\LocalService",
  Description:"Показатели оборудования и счётчики ошибок Windows. Управляется школьным IT."})
 if err!=nil{return err}
 defer s.Close()
 defer func(){if !ok{s.Delete()}}()
 // Restart after a crash through standard SCM recovery; UAC stays enabled.
 if err=s.SetRecoveryActions([]mgr.RecoveryAction{{Type:mgr.ServiceRestart,Delay:5*time.Second},{Type:mgr.ServiceRestart,Delay:30*time.Second}},86400);err!=nil{return err}
 if err=s.SetRecoveryActionsOnNonCrashFailures(true);err!=nil{return err}
 sid,_,_,err:=windows.LookupSID("","NT SERVICE\\"+name)
 if err!=nil{return err}
 access:=filepath.Join(root,"access")
 if err=prepareMaterials(filepath.Dir(root),sid.String());err!=nil{return err}
 if err=prepareApps(filepath.Dir(root),sid.String());err!=nil{return err}
 if err=protectedDir(access,false,sid.String());err!=nil{return err}
 cache:=filepath.Join(root,"cache")
 if err=protectedDir(cache,true,sid.String());err!=nil{return err}
 if !rebuild(cache){return errors.New("Не удалось создать кеш агента.")}
 fmt.Println("Подключение к",server)
 var c Config
 if err=send(context.Background(),server+"/api/enroll",map[string]string{"code":code},"",&c);err!=nil{return fmt.Errorf("Привязка ноутбука: %w",err)}
 if !c.valid(){return errors.New("Неверный ответ сервера.")}
 raw,err:=json.Marshal(c);if err!=nil{return err}
 if err=os.WriteFile(filepath.Join(access,"device.json"),raw,0600);err!=nil{return err}
 if err=s.Start();err!=nil{return err}
 ok=true
 fmt.Println("Агент установлен для",c.Device,"· ожидаю первый замер")
 // Service-side proxy discovery and the initial hardware inventory may run
 // longer than the interactive preflight. Never retry a consumed pairing code.
 for n:=0;n<120;n++{
  if n%4==0{
   st,queryErr:=s.Query()
   if queryErr==nil && st.State==svc.Stopped{
    return errors.New("Служба остановилась до первого замера. Проверьте LabWatchHealth в службах Windows и журнал системы.")
   }
  }
  if _,err=os.Stat(filepath.Join(cache,"accepted.txt"));err==nil{fmt.Println("Сервер подтвердил замер. Откройте «Устройства» в LabWatch.");return nil}
  time.Sleep(500*time.Millisecond)
 }
 return errors.New("Служба установлена, но замер ещё не подтверждён. Проверьте сеть и status. Повторно устанавливать не нужно.")
}
func run()error{
 base,err:=windows.KnownFolderPath(windows.FOLDERID_ProgramFiles,0);if err!=nil{return err}
 root:=filepath.Join(base,name)
 service,err:=svc.IsWindowsService();if err!=nil{return err}
 if service{return svc.Run(name,monitor{root})}
 if len(os.Args)==1{return interactive()}
 if len(os.Args)==2 && os.Args[1]=="check"{return verifyConnection()}
 if len(os.Args)!=2{return errors.New(fmt.Sprintf("Проверка сети: .\\LabWatch-%s.exe check. От имени администратора: .\\LabWatch-%s.exe install | status | apps | remove",version,version))}
 if !windows.GetCurrentProcessToken().IsElevated(){return errors.New("Откройте PowerShell от имени администратора Windows.")}
 m,err:=mgr.Connect();if err!=nil{return err};defer m.Disconnect()
 if os.Args[1]=="install"{return install(m,root)}
 if os.Args[1]=="apps"{return localApps(root)}
 if os.Args[1]!="status"&&os.Args[1]!="remove"{return errors.New("Допустимы install, status, apps и remove.")}
 s,err:=m.OpenService(name);if err!=nil{return err};defer s.Close()
 config,err:=s.Config();if err!=nil{return err}
 if !strings.EqualFold(strings.Trim(config.BinaryPathName,"\""),filepath.Join(root,"LabWatch.exe"))||!plainDir(root){
  return errors.New("Путь службы не совпадает. Обратитесь к IT.")
 }
 st,err:=s.Query();if err!=nil{return err}
 if os.Args[1]=="status"{
  fmt.Println("LabWatch, служба запущена:",st.State==svc.Running)
  if plainDir(filepath.Join(root,"cache")){
   if f,e:=os.Stat(filepath.Join(root,"cache","accepted.txt"));e==nil{fmt.Println("Подтверждённый замер (отметка обновляется раз в минуту):",f.ModTime());return nil}
  }
  fmt.Println("Подтверждённых замеров пока нет.")
  return nil
 }
 if st.State!=svc.Stopped{
  if _,err=s.Control(svc.Stop);err!=nil{return err}
  for i:=0;i<60;i++{
   st,err=s.Query();if err!=nil{return err}
   if st.State==svc.Stopped{break}
   time.Sleep(250*time.Millisecond)
  }
  if st.State!=svc.Stopped{return errors.New("Служба не остановилась. Проверьте status.")}
 }
 if err=s.Delete();err!=nil{return err}
 time.Sleep(500*time.Millisecond)
 if err=cleanup(root);err!=nil{return err}
 fmt.Println("Служба и локальный доступ удалены. Отзовите доступ в карточке ПК.")
 return nil
}
func main(){
 service,err:=svc.IsWindowsService()
 if err!=nil{fmt.Fprintln(os.Stderr,err);os.Exit(1)}
 gui:=!service && (len(os.Args)==1 || (len(os.Args)==2 && (os.Args[1]=="interactive-install" || os.Args[1]=="interactive-apps")))
 if gui && len(os.Args)==2{os.Args[1]=strings.TrimPrefix(os.Args[1],"interactive-")}
 elevated:=windows.GetCurrentProcessToken().IsElevated()
 if gui && elevated && (len(os.Args)==2 && os.Args[1]=="install" || len(os.Args)==1){
  src,_:=os.Executable()
  base,_:=windows.KnownFolderPath(windows.FOLDERID_ProgramFiles,0)
  if !strings.EqualFold(src,filepath.Join(base,name,"LabWatch.exe")){
   if plainDir(filepath.Join(base,name)) && plainDir(filepath.Join(base,name,"access")){
    if prompt("LabWatch · Управление","LabWatch уже установлен. Удалить службу и локальный ключ с этого компьютера? «Нет» оставит всё без изменений. Доступ в кабинете отзывается отдельно.",0x134)!=6{return}
    os.Args=[]string{src,"remove"}
   }else if prompt("LabWatch","Установить службу диагностики школьного ПК? Она передаёт технические показатели и счётчики системных ошибок в кабинет LabWatch.",0x124)!=6{return}
  }
 }
 if err=run();err!=nil{
  fmt.Fprintln(os.Stderr,err)
  if gui{prompt("LabWatch · Нужна проверка",err.Error(),0x30)}
  os.Exit(1)
 }
 if gui && elevated && len(os.Args)==2 && os.Args[1]=="remove"{prompt("LabWatch","Служба и локальный ключ удалены. Проверьте отзыв доступа в кабинете.",0x40);return}
 if gui && elevated{prompt("LabWatch","Готово. Проверьте состояние устройства и заявки в кабинете.",0x40)}
}
