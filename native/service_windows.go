package main
import (
 "context"
 "encoding/json"
 "errors"
 "os"
 "path/filepath"
 "time"
 "golang.org/x/sys/windows/svc"
)
type monitor struct{root string}
type change struct{kind string; at time.Time}

func (m monitor) Execute(_ []string,in <-chan svc.ChangeRequest, out chan<- svc.Status)(bool,uint32){
 out<-svc.Status{State:svc.StartPending}
 raw,err:=os.ReadFile(filepath.Join(m.root,"device.json"))
 var c Config
 if err!=nil||json.Unmarshal(raw,&c)!=nil||!c.valid(){return false,13}
 ctx,cancel:=context.WithCancel(context.Background());defer cancel()
 notices:=make(chan change,4);done:=make(chan error,1)
 go func(){done<-c.loop(ctx,filepath.Join(m.root,"cache"),notices)}()
 current:=svc.Status{State:svc.Running,Accepts:svc.AcceptStop|svc.AcceptShutdown|svc.AcceptPowerEvent}
 out<-current
 for{
  select{
  case <-done:return false,0
  case req:=<-in:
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
func(c Config)loop(ctx context.Context,dir string,notices <-chan change)error{
 paused:=true
 var lastLog time.Time
 var pending map[string]any
 var check string
 ticker:=time.NewTicker(10*time.Second);defer ticker.Stop()
 immediate:=true
 for{
  if !immediate {
   select{
   case <-ctx.Done():return nil
   case note:=<-notices:
    if note.kind=="suspending"&&time.Now().Unix()-note.at.Unix()>2{continue}
    if !paused{
     short,cancel:=context.WithTimeout(ctx,1500*time.Millisecond)
     err:=c.post(short,"power",map[string]string{"event_id":nonce(),"kind":note.kind},&Reply{})
     cancel()
     if errors.Is(err,revoked){return err}
    }
    if note.kind=="suspending"{continue}
   case <-ticker.C:
   }
  }
  immediate=false
  if ctx.Err()!=nil{return nil}
  if paused{
   var policy Reply
   err:=c.post(ctx,"control",struct{}{},&policy)
   if errors.Is(err,revoked){return err}
   if err!=nil || policy.Paused{continue}
   paused=false
  }
  if pending!=nil{
   err:=c.post(ctx,"result",pending,&Reply{})
   if errors.Is(err,revoked){return err}
   if err!=nil && !errors.Is(err,conflict){continue}
   pending=nil
  }
  data,err:=measure(dir,c.Repair);if err!=nil{continue}
  withLogs:=time.Since(lastLog)>=5*time.Minute||check!=""
  if withLogs{data["system_events"]=summary()}
  if check!=""{data["diagnostic_id"]=check}
  if len(notices)>0{continue}
  var r Reply
  err=c.post(ctx,"telemetry",data,&r)
  if errors.Is(err,revoked){return err}
  if err!=nil{continue}
  if r.Paused{paused=true;check="";continue}
  if withLogs{lastLog=time.Now()}
  os.WriteFile(filepath.Join(dir,"accepted.txt"),[]byte(time.Now().Format(time.RFC3339)),0600)
  check=""
  if actionID.MatchString(r.Diagnostic){check=r.Diagnostic;immediate=true}
  if r.Job!=nil && actionID.MatchString(r.Job.ID) && len(notices)==0 && ctx.Err()==nil{
   ok:=c.repair(dir,r.Job)
   detail:="Проверка кеша не пройдена. Нужен специалист."
   if ok{detail="Служебный кеш LabWatch восстановлен."}
   pending=map[string]any{"job_id":r.Job.ID,"success":ok,"detail":detail}
   immediate=true
  }
 }
}

