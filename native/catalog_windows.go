package main
import (
 "context"
 "encoding/json"
 "errors"
 "fmt"
 "os"
 "os/exec"
 "path/filepath"
 "strings"
 "unsafe"
 "golang.org/x/sys/windows"
)

func prompt(title,body string,flags uintptr)uintptr{
 t,_:=windows.UTF16PtrFromString(title)
 b,_:=windows.UTF16PtrFromString(body)
 result,_,_:=windows.NewLazySystemDLL("user32.dll").NewProc("MessageBoxW").Call(0,uintptr(unsafe.Pointer(b)),uintptr(unsafe.Pointer(t)),flags)
 return result
}

// Never resolve an elevated executable from the current directory or PATH.
// Fail closed if IT has not installed the Microsoft App Installer package.
func localWinget()(string,error){
 dir,err:=windows.KnownFolderPath(windows.FOLDERID_ProgramFiles,0)
 if err!=nil{return "",err}
 root:=filepath.Join(dir,"WindowsApps")
 matches,_:=filepath.Glob(filepath.Join(root,"Microsoft.DesktopAppInstaller_*_x64__8wekyb3d8bbwe","winget.exe"))
 for i:=len(matches)-1;i>=0;i--{
  p:=matches[i]
  f,e:=os.Lstat(p)
  if e==nil && f.Mode().IsRegular() && plainDir(filepath.Dir(p)) && plainDir(root){return p,nil}
 }
 return "",errors.New("Не найден штатный WinGet x64. Проверьте Microsoft App Installer с IT. Заявки остаются в кабинете.")
}

// Only the on-site administrator can enter this foreground workflow. The
// monitoring service never invokes it. Each product gets a separate prompt.
func localApps(root string)error{
 if !windows.GetCurrentProcessToken().IsElevated(){return errors.New("Требуются права локального администратора.")}
 if !plainDir(filepath.Join(root,"access")){return errors.New("Обновите агент до версии 0.8.")}
 raw,err:=os.ReadFile(filepath.Join(root,"access","device.json"));if err!=nil{return err}
 var c Config
 if json.Unmarshal(raw,&c)!=nil||!c.valid(){return errors.New("Нужна повторная привязка.")}
 var queue struct{Items []ticket}
 ctx:=context.Background()
 if err=c.post(ctx,"apps",struct{}{},&queue);err!=nil{return err}
 if len(queue.Items)==0{fmt.Println("Нет доступных заявок. Проверьте выдачу, паузу и раздел «Установки».");return nil}
 path,err:=localWinget();if err!=nil{return err}
 for _,t:=range queue.Items{
  app,ok:=t.lookup();if !ok{continue}
  args,valid:=t.arguments();if !valid{continue}
  action:="Установка";if args[0]=="upgrade"{action="Обновление"}
  msg:=fmt.Sprintf("%s · %s · %s\nТочное совпадение %s %s в каталоге WinGet.\n\nДа — продолжить. Нет — отклонить заявку. Отмена — выйти без изменений.",c.Device,action,app.Display,args[1],app.ID)
  decision:=prompt("LabWatch · "+action+" для всех пользователей",msg,0x123)
  report:=func(state string)error{return c.post(ctx,"apps-result",map[string]string{"id":t.ID,"status":state},&Reply{})}
  if decision==7{if err=report("declined");err!=nil{return err};continue}
  if decision!=6{return nil}
  if err=report("start");err!=nil{return err}
  cmd:=exec.Command(path,args...)
  cmd.Dir=filepath.Dir(path)
  cmd.Stdin,cmd.Stdout,cmd.Stderr=os.Stdin,os.Stdout,os.Stderr
  status:="finished"
  if err=cmd.Run();err!=nil{status="failed";fmt.Println("WinGet не подтвердил результат:",app.Display,err)}
  if err=report(status);err!=nil{return errors.New("Результат не отправлен. Проверьте установку вручную.")}
 }
 return nil
}

// An explicit double-click launches the visible installer with normal Windows
// consent. Arguments are compile-time constants. CLI use remains supported.
func interactive()error{
 path,err:=os.Executable();if err!=nil{return err}
 base,err:=windows.KnownFolderPath(windows.FOLDERID_ProgramFiles,0);if err!=nil{return err}
 mode:="install"
 if strings.EqualFold(path,filepath.Join(base,name,"LabWatch.exe")){mode="apps"}
 if !windows.GetCurrentProcessToken().IsElevated(){
  verb,_:=windows.UTF16PtrFromString("runas")
  file,_:=windows.UTF16PtrFromString(path)
  arg,_:=windows.UTF16PtrFromString("interactive-"+mode)
  return windows.ShellExecute(0,verb,file,arg,nil,windows.SW_SHOWNORMAL)
 }
 os.Args=[]string{path,mode}
 return run()
}
