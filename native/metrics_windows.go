package main
import (
 "errors"
 "path/filepath"
 "time"
 "unsafe"
 "golang.org/x/sys/windows"
)
var kernel=windows.NewLazySystemDLL("kernel32.dll")
var timesFn=kernel.NewProc("GetSystemTimes")
var memFn=kernel.NewProc("GlobalMemoryStatusEx")
var powerFn=kernel.NewProc("GetSystemPowerStatus")
var eventDLL=windows.NewLazySystemDLL("wevtapi.dll")
var query=eventDLL.NewProc("EvtQuery")
var next=eventDLL.NewProc("EvtNext")
var closeEvt=eventDLL.NewProc("EvtClose")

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
 var memory struct{Size,Load uint32;Fields [7]uint64}
 memory.Size=uint32(unsafe.Sizeof(memory))
 r,_,_:=memFn.Call(uintptr(unsafe.Pointer(&memory)))
 if r==0{return nil,errors.New("Нет данных о памяти")}
 var avail,total,free uint64
 vol,_:=windows.UTF16PtrFromString(filepath.VolumeName(dir)+"\\")
 if err:=windows.GetDiskFreeSpaceEx(vol,&avail,&total,&free);err!=nil||total==0{return nil,errors.New("Нет данных о диске")}
 data:=map[string]any{"agent_version":version,"sample_id":nonce(),"measured_at":time.Now().Unix(),
  "cpu":max(0.0,min(cpu,100.0)),"ram":memory.Load,"disk":100*float64(total-free)/float64(total),
  "cache_ok":cacheOK(dir),"remediation_enabled":repair}
 var power struct{ AC,Flag,Percent,Reserved byte;Remaining,Full uint32 }
 if r,_,_:=powerFn.Call(uintptr(unsafe.Pointer(&power)));r!=0{
  if power.Flag&128==0 && power.Percent<=100{data["battery"]=power.Percent}
  if power.AC<=1{data["charging"]=power.AC==1}
 }
 return data,nil
}

