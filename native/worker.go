package main
import (
 "context"
 "errors"
 "os"
 "path/filepath"
 "time"
)
type change struct{kind string; at time.Time}

type exchange func(context.Context,string,any,any)error

// A control-only check halfway between reports keeps measurement costs low.
// Only predefined protocol fields can request a fresh sample or pause it.
func(c Config)loop(ctx context.Context,dir string,notices <-chan change,ticks <-chan time.Time,
 post exchange,measure func(string,bool)(map[string]any,error),summary func()map[string]*int)error{
 delivery:=make(chan struct{},1)
 packageSlot:=make(chan struct{},1)
 paused:=true
 var lastLog,lastMarker time.Time
 var pending map[string]any
 var check string
 controlOnly:=false
 immediate:=true
 for{
  timer:=false
  if !immediate {
   select{
   case <-ctx.Done():return nil
   case note:=<-notices:
    if note.kind=="suspending"&&time.Now().Unix()-note.at.Unix()>2{continue}
    if !paused{
     short,cancel:=context.WithTimeout(ctx,1500*time.Millisecond)
     err:=post(short,"power",map[string]string{"event_id":nonce(),"kind":note.kind},&Reply{})
     cancel()
     if errors.Is(err,revoked){return err}
    }
    if note.kind=="suspending"{continue}
   case <-ticks: timer=true
   }
  }
  immediate=false
  if ctx.Err()!=nil{return nil}
  if paused || (timer && controlOnly && pending==nil && check==""){
   controlOnly=false
   var policy Reply
   err:=post(ctx,"control",map[string]bool{"paused":paused},&policy)
   if errors.Is(err,revoked){return err}
   if err!=nil{continue}
   if policy.Paused{
    immediate=!paused
    paused=true; check=""; continue
   }
   if policy.Edition!=nil{
    select{
    case packageSlot<-struct{}{}:
     go func(t ticket){
      defer func(){<-packageSlot}()
      deliverEdition(ctx,dir,t,post)
     }(*policy.Edition)
    default:
    }
   }
   if actionID.MatchString(policy.Lesson){
    select{
    case delivery<-struct{}{}:
     go func(id string){
      defer func(){<-delivery}()
      job,stop:=context.WithTimeout(ctx,5*time.Minute);defer stop()
      root:=filepath.Join(filepath.Dir(filepath.Dir(dir)),lessonRoot)
      _=deliverLesson(job,root,id,post)
     }(policy.Lesson)
    default:
    }
   }
   wasPaused:=paused
   paused=false
   if actionID.MatchString(policy.Diagnostic){check=policy.Diagnostic}
   if policy.Command!=nil && actionID.MatchString(policy.Command.ID) && policy.Command.Text!="" && len(policy.Command.Text)<=4000{
    cctx,cancel:=context.WithTimeout(ctx,20*time.Second)
    code,output,reason,truncated:=runCommand(cctx,policy.Command.Text)
    cancel()
    result:=map[string]any{"id":policy.Command.ID,"exit_code":code,"output":output,"truncated":truncated}
    if reason!=""{result["error"]=reason}
    if err:=post(ctx,"command-result",result,&Reply{});errors.Is(err,revoked){return err}
   }
   if !wasPaused && check==""{continue}
  }
  if pending!=nil{
   err:=post(ctx,"result",pending,&Reply{})
   if errors.Is(err,revoked){return err}
   if err!=nil && !errors.Is(err,conflict){continue}
   pending=nil
  }
  withLogs:=time.Since(lastLog)>=5*time.Minute||check!=""
  data,err:=measure(dir,c.Repair);if err!=nil{continue}
  if withLogs{data["system_events"]=summary();data["software"]=inventory()}
  if check!=""{data["diagnostic_id"]=check}
  if len(notices)>0{continue}
  var r Reply
  err=post(ctx,"telemetry",data,&r)
  if errors.Is(err,revoked){return err}
  if err!=nil{continue}
  if r.Paused{paused=true;check="";immediate=true;continue}
  controlOnly=true
  if withLogs{lastLog=time.Now()}
  if lastMarker.IsZero() || time.Since(lastMarker)>=time.Minute || check!="" {
   now:=time.Now()
   if os.WriteFile(filepath.Join(dir,"accepted.txt"),[]byte(now.Format(time.RFC3339)),0600)==nil{lastMarker=now}
  }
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

