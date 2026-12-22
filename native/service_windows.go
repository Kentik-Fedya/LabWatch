package main
import (
 "context"
 "encoding/json"
 "os"
 "path/filepath"
 "time"
 "golang.org/x/sys/windows/svc"
)
type monitor struct{root string}
func (m monitor) Execute(_ []string,in <-chan svc.ChangeRequest, out chan<- svc.Status)(bool,uint32){
 out<-svc.Status{State:svc.StartPending}
 raw,err:=os.ReadFile(filepath.Join(m.root,"access","device.json"))
 var c Config
 if err!=nil||json.Unmarshal(raw,&c)!=nil||!c.valid(){return false,13}
 ctx,cancel:=context.WithCancel(context.Background());defer cancel()
 notices:=make(chan change,4);done:=make(chan error,1)
 go func(){
  ticker:=time.NewTicker(3*time.Second);defer ticker.Stop()
  done<-c.loop(ctx,filepath.Join(m.root,"cache"),notices,ticker.C,c.post,measure,summary)
 }()
 current:=svc.Status{State:svc.Running,Accepts:svc.AcceptStop|svc.AcceptShutdown|svc.AcceptPowerEvent}
 out<-current
 for{
  select{
  case <-done:return false,0
  case req,ok:=<-in:
   if !ok{return false,0}
   switch req.Cmd{
   case svc.Shutdown,svc.Stop:
    out<-svc.Status{State:svc.StopPending}; cancel()
    select{case <-done:case <-time.After(5*time.Second):}
    return false,0
   case svc.Interrogate:out<-current
   case svc.PowerEvent:
    typ:=""
    switch req.EventType{case 4:typ="suspending";case 6,7,18:typ="resumed"}
    if typ!=""{select{case notices<-change{typ,time.Now()}:default:}}
   }
  }
 }
}
