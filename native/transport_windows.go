// Use the Windows HTTPS client and its automatic system/per-user proxy policy.
// There is no user-configurable host, direct fallback, automatic credential
// forwarding, certificate exception, or retry of one-time enrollment.
package main

import (
 "context"
 "errors"
 "net/url"
 "runtime"
 "strings"
 "sync"
 "syscall"
 "time"
 "unsafe"

 "golang.org/x/sys/windows"
)

const (
 winAutoProxy = 4 // WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY
 winSecure = 0x00800000 // WINHTTP_FLAG_SECURE
 winDisableFeatures = 63
 winNoCookiesRedirectsOrAuth = 1 | 2 | 4
 winSecureProtocols = 84
 winTLS12 = 0x800
 winTLS13 = 0x2000
 winCodeAsNumber = 19 | 0x20000000
)

var (
 wh = windows.NewLazySystemDLL("winhttp.dll")
 whOpen = wh.NewProc("WinHttpOpen")
 whClose = wh.NewProc("WinHttpCloseHandle")
 whConnect = wh.NewProc("WinHttpConnect")
 whRequest = wh.NewProc("WinHttpOpenRequest")
 whOption = wh.NewProc("WinHttpSetOption")
 whTimeouts = wh.NewProc("WinHttpSetTimeouts")
 whSend = wh.NewProc("WinHttpSendRequest")
 whReceive = wh.NewProc("WinHttpReceiveResponse")
 whQuery = wh.NewProc("WinHttpQueryHeaders")
 whRead = wh.NewProc("WinHttpReadData")
 whMu sync.Mutex
 whSession uintptr
)

func whFail(step string,err error)error{
 var code syscall.Errno
 errors.As(err,&code)
 return networkFailure(step,uint32(code))
}

func whSet(handle,option uintptr,value uint32)error{
 ok,_,e:=whOption.Call(handle,option,uintptr(unsafe.Pointer(&value)),4)
 if ok==0{return whFail("Настройка HTTPS",e)}
 return nil
}

// Share the session (proxy configuration and connection pool) for the lifetime
// of one service process. A failure during setup never leaves a half-open session.
func windowsSession()(uintptr,error){
 whMu.Lock()
 defer whMu.Unlock()
 if whSession!=0{return whSession,nil}
 name,_:=windows.UTF16PtrFromString("LabWatch/"+version)
 session,_,e:=whOpen.Call(uintptr(unsafe.Pointer(name)),winAutoProxy,0,0,0)
 if session==0{return 0,whFail("Открытие WinHTTP",e)}
 if err:=whSet(session,winSecureProtocols,winTLS12|winTLS13);err!=nil{
  // Older supported Windows releases may not know the TLS 1.3 option.
  if err=whSet(session,winSecureProtocols,winTLS12);err!=nil{
   whClose.Call(session)
   return 0,err
  }
 }
 whSession=session
 return session,nil
}

func platformRequest(ctx context.Context,method,target string,body []byte,token string)(int,[]byte,error){
 if err:=ctx.Err();err!=nil{return 0,nil,err}
 uri,err:=url.Parse(target)
 if err!=nil || uri.User!=nil || uri.Scheme!="https" || "https://"+uri.Host!=server || uri.RawQuery!="" || uri.Fragment!="" ||
  (method!="GET"&&method!="POST") || (method=="GET"&&(uri.Path!="/health"||token!=""||len(body)!=0)) ||
  (method=="POST"&&!strings.HasPrefix(uri.Path,"/api/")) || (token!=""&&!tokenID.MatchString(token)){
  return 0,nil,errors.New("Некорректный адрес или тип запроса LabWatch.")
 }
 session,err:=windowsSession()
 if err!=nil{return 0,nil,err}
 host,_:=windows.UTF16PtrFromString(uri.Hostname())
 conn,_,e:=whConnect.Call(session,uintptr(unsafe.Pointer(host)),443,0)
 if conn==0{return 0,nil,whFail("Адрес сервера",e)}
 defer whClose.Call(conn)
 verb,_:=windows.UTF16PtrFromString(method)
 path,_:=windows.UTF16PtrFromString(uri.EscapedPath())
 req,_,e:=whRequest.Call(conn,uintptr(unsafe.Pointer(verb)),uintptr(unsafe.Pointer(path)),0,0,0,winSecure)
 if req==0{return 0,nil,whFail("Подготовка запроса",e)}
 defer runtime.KeepAlive(body)
 defer whClose.Call(req)
 if err=whSet(req,winDisableFeatures,winNoCookiesRedirectsOrAuth);err!=nil{return 0,nil,err}
 wait:=uintptr(15000)
 if until,ok:=ctx.Deadline();ok{
  ms:=time.Until(until).Milliseconds()
  if ms<=0{return 0,nil,context.DeadlineExceeded}
  wait=min(wait,uintptr(ms))
 }
 ok,_,e:=whTimeouts.Call(req,min(wait,uintptr(8000)),wait,wait,wait)
 if ok==0{return 0,nil,whFail("Настройка ожидания",e)}
 headers:="Accept: application/json\r\n"
 if method=="POST"{headers+="Content-Type: application/json\r\n"}
 if token!=""{headers+="Authorization: Bearer "+token+"\r\n"}
 h,_:=windows.UTF16FromString(headers)
 var data *byte
 if len(body)>0{data=&body[0]}
 if err=ctx.Err();err!=nil{return 0,nil,err}
 ok,_,e=whSend.Call(req,uintptr(unsafe.Pointer(&h[0])),uintptr(len(h)-1),uintptr(unsafe.Pointer(data)),uintptr(len(body)),uintptr(len(body)),0)
 if ok==0{return 0,nil,whFail("Соединение с LabWatch",e)}
 ok,_,e=whReceive.Call(req,0)
 if ok==0{return 0,nil,whFail("Ожидание ответа",e)}
 var status uint32
 size:=uint32(4)
 ok,_,e=whQuery.Call(req,winCodeAsNumber,0,uintptr(unsafe.Pointer(&status)),uintptr(unsafe.Pointer(&size)),0)
 if ok==0{return 0,nil,whFail("Статус HTTP",e)}
 if status!=200{return int(status),nil,nil}
 var buf [8192]byte
 var result []byte
 for {
  if err=ctx.Err();err!=nil{return 0,nil,err}
  var n uint32
  ok,_,e=whRead.Call(req,uintptr(unsafe.Pointer(&buf[0])),uintptr(len(buf)),uintptr(unsafe.Pointer(&n)))
  if ok==0{return 0,nil,whFail("Чтение ответа",e)}
  if n==0{break}
  if n>uint32(len(buf))||len(result)+int(n)>maxReply{return 0,nil,errors.New("Слишком большой ответ LabWatch.")}
  result=append(result,buf[:n]...)
 }
 return int(status),result,nil
}
