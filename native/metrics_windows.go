package main
import (
 "context"
 "errors"
 "os/exec"
 "path/filepath"
 "sort"
 "strconv"
 "strings"
 "sync"
 "time"
 "unsafe"
 "golang.org/x/sys/windows"
 "golang.org/x/sys/windows/registry"
)
var kernel=windows.NewLazySystemDLL("kernel32.dll")
var timesFn=kernel.NewProc("GetSystemTimes")
var memFn=kernel.NewProc("GlobalMemoryStatusEx")
var powerFn=kernel.NewProc("GetSystemPowerStatus")
var eventDLL=windows.NewLazySystemDLL("wevtapi.dll")
var query=eventDLL.NewProc("EvtQuery")
var next=eventDLL.NewProc("EvtNext")
var closeEvt=eventDLL.NewProc("EvtClose")
var tickFn=kernel.NewProc("GetTickCount64")
var wininet=windows.NewLazySystemDLL("wininet.dll")
var internetConnected=wininet.NewProc("InternetGetConnectedState")
var versionOnce sync.Once
var versionName string
var healthMu sync.Mutex
var healthChecked time.Time
var healthDisk string
var healthTemp *float64

// Keep only printable identifier characters and bound the length accepted by API.
func cleanText(s string,limit int)string{
 out:=[]rune{}
 for _,r:=range s{
  if r>=0x20&&r!=0x7f&&r!='<'&&r!='>'{out=append(out,r)}
  if len(out)>=limit{break}
 }
 return strings.TrimSpace(string(out))
}

func windowsVersion()string{
 versionOnce.Do(func(){
  k,err:=registry.OpenKey(registry.LOCAL_MACHINE,`SOFTWARE\Microsoft\Windows NT\CurrentVersion`,registry.QUERY_VALUE)
  if err!=nil{return}
  defer k.Close()
  product,_,_:=k.GetStringValue("ProductName")
  display,_,_:=k.GetStringValue("DisplayVersion")
  build,_,_:=k.GetStringValue("CurrentBuildNumber")
  if n,e:=strconv.Atoi(build);e==nil&&n>=22000&&strings.Contains(product,"Windows 10"){
   product=strings.Replace(product,"Windows 10","Windows 11",1)
  }
  parts:=[]string{}
  if product!=""{parts=append(parts,product)}
  if display!=""{parts=append(parts,"("+display+")")}
  if build!=""{parts=append(parts,build)}
  versionName=cleanText(strings.Join(parts," "),90)
 })
 return versionName
}

func uptimeSeconds()(int,bool){
 r,_,_:=tickFn.Call()
 if r==0{return 0,false}
 return int(r/1000),true
}

func networkUp()bool{
 var flags uint32
 r,_,_:=internetConnected.Call(uintptr(unsafe.Pointer(&flags)),0)
 return r!=0
}

// Installed software names from the standard machine uninstall registry views.
// Never read user documents, license keys or command lines.
func inventory()[]string{
 roots:=[]string{`SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall`,`SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall`}
 seen:=map[string]bool{}
 result:=[]string{}
 for _,root:=range roots{
  k,err:=registry.OpenKey(registry.LOCAL_MACHINE,root,registry.READ)
  if err!=nil{continue}
  names,err:=k.ReadSubKeyNames(-1)
  k.Close()
  if err!=nil{continue}
  for _,sub:=range names{
   sk,err:=registry.OpenKey(registry.LOCAL_MACHINE,root+`\`+sub,registry.QUERY_VALUE)
   if err!=nil{continue}
   name,_,_:=sk.GetStringValue("DisplayName")
   sys,_,_:=sk.GetIntegerValue("SystemComponent")
   parent,_,_:=sk.GetStringValue("ParentKeyName")
   sk.Close()
   name=cleanText(name,78)
   key:=strings.ToLower(name)
   if name==""||sys==1||parent!=""||seen[key]{continue}
   seen[key]=true
   result=append(result,name)
   if len(result)>=50{sort.Strings(result);return result}
  }
 }
 sort.Strings(result)
 return result
}

// Best-effort SMART health and thermal zone temperature. Some drivers and
// LocalService contexts do not expose WMI data; missing values are omitted.
func healthInfo()(string,*float64){
 healthMu.Lock();defer healthMu.Unlock()
 if !healthChecked.IsZero()&&time.Since(healthChecked)<5*time.Minute{return healthDisk,healthTemp}
 healthChecked=time.Now();healthDisk,healthTemp="",nil
 shell,err:=powerShellPath();if err!=nil{return healthDisk,healthTemp}
 ctx,cancel:=context.WithTimeout(context.Background(),6*time.Second);defer cancel()
 script:="$ErrorActionPreference='SilentlyContinue'; $h=Get-PhysicalDisk | Select-Object -First 1 -ExpandProperty HealthStatus; if(-not $h){$h='unknown'}; $t=Get-CimInstance -Namespace root/WMI -ClassName MSAcpi_ThermalZoneTemperature | Select-Object -First 1 -ExpandProperty CurrentTemperature; Write-Output ('{0}|{1}' -f $h,$t)"
 cmd:=exec.CommandContext(ctx,shell,"-NoProfile","-NonInteractive","-Command",script)
 out,err:=cmd.Output();if err!=nil||ctx.Err()!=nil{return healthDisk,healthTemp}
 healthDisk,healthTemp=parseHealthOutput(string(out))
 return healthDisk,healthTemp
}

// Only aggregate counts for fixed error categories. Never render event text,
// user names, process names, device serials, command lines or file paths.
func events(channel,filter string)*int{
 ch,_:=windows.UTF16PtrFromString(channel)
 q,_:=windows.UTF16PtrFromString("*[System[TimeCreated[timediff(@SystemTime) <= 86400000] and ("+filter+")]]")
 h,_,_:=query.Call(0,uintptr(unsafe.Pointer(ch)),uintptr(unsafe.Pointer(q)),0x201)
 if h==0{return nil}
 defer closeEvt.Call(h)
 count:=0
 for count<30{
  var item uintptr
  var n uint32
  ok,_,code:=next.Call(h,1,uintptr(unsafe.Pointer(&item)),300,0,uintptr(unsafe.Pointer(&n)))
  if ok==0{
   if code==windows.ERROR_NO_MORE_ITEMS{return &count}
   return nil
  }
  if n!=1||item==0{return nil}
  closeEvt.Call(item);count++
 }
 return &count
}
func summary()map[string]*int{
 return map[string]*int{
  "restarts":events("System","Provider[@Name='Microsoft-Windows-Kernel-Power'] and EventID=41"),
  "disk":events("System","(Provider[@Name='disk'] and (EventID=7 or EventID=51 or EventID=153)) or (Provider[@Name='Ntfs'] and EventID=55)"),
  "crashes":events("Application","(Provider[@Name='Application Error'] and EventID=1000) or (Provider[@Name='Application Hang'] and EventID=1002)"),
 }
}
func times()(uint64,uint64,bool){
 var idle,k,user uint64
 ok,_,_:=timesFn.Call(uintptr(unsafe.Pointer(&idle)),uintptr(unsafe.Pointer(&k)),uintptr(unsafe.Pointer(&user)))
 return idle,k+user,ok!=0
}
func measure(dir string,repair bool)(map[string]any,error){
 i0,t0,ok:=times()
 time.Sleep(250*time.Millisecond)
 i1,t1,ok2:=times()
 if !ok||!ok2||t1<=t0{return nil,errors.New("Не удалось измерить загрузку CPU")}
 cpu:=100-100*float64(i1-i0)/float64(t1-t0)
 var memory struct{Size,Load uint32;TotalPhys,AvailPhys uint64;Other [5]uint64}
 memory.Size=uint32(unsafe.Sizeof(memory))
 r,_,_:=memFn.Call(uintptr(unsafe.Pointer(&memory)))
 if r==0{return nil,errors.New("Нет данных о памяти")}
 var avail,total,free uint64
 vol,_:=windows.UTF16PtrFromString(filepath.VolumeName(dir)+"\\")
 if err:=windows.GetDiskFreeSpaceEx(vol,&avail,&total,&free);err!=nil||total==0||free>total{return nil,errors.New("Нет данных о диске")}
 data:=map[string]any{"agent_version":version,"sample_id":nonce(),"measured_at":time.Now().Unix(),
  "cpu":max(0.0,min(cpu,100.0)),"ram":memory.Load,"disk":100*float64(total-free)/float64(total),
  "cache_ok":cacheOK(dir),"remediation_enabled":repair,"network":networkUp()}
 addCapacity(data,memory.TotalPhys,memory.AvailPhys,total,free)
 if v:=windowsVersion();v!=""{data["windows_version"]=v}
 if seconds,ok:=uptimeSeconds();ok{data["uptime"]=seconds}
 var power struct{ AC,Flag,Percent,Reserved byte;Remaining,Full uint32 }
 if r,_,_:=powerFn.Call(uintptr(unsafe.Pointer(&power)));r!=0{
  if power.Flag&128==0 && power.Percent<=100{data["battery"]=power.Percent}
  if power.AC<=1{data["charging"]=power.AC==1}
 }
 health,temp:=healthInfo()
 if health!=""{data["disk_health"]=health}
 if temp!=nil{data["temperature"]=*temp}
 return data,nil
}
