package main
import (
 "context"
 "os"
 "path/filepath"
 "testing"
 "time"
)

// Simulate the real worker's schedule with a deterministic clock and a fake
// transport. No network, Windows service or user data is required.
func TestWorkerControls(t *testing.T) {
 ctx,cancel:=context.WithTimeout(context.Background(),2*time.Second)
 defer cancel()
 ticks:=make(chan time.Time,12)
 for n:=0;n<12;n++{ticks<-time.Unix(int64(5*n),0)}
 requestID:=nonce()
 dir:=t.TempDir()
 marker:=filepath.Join(dir,"accepted.txt")
 calls,samples,logs:=0,0,0
 expected:=[]string{"control","telemetry","control","telemetry","control","telemetry","control","control","control","control","telemetry","control"}
 post:=func(_ context.Context,path string,body any,resp any)error{
  if calls>=len(expected)||path!=expected[calls]{t.Fatalf("step %d: unexpected %s",calls,path)}
  step:=calls;calls++
  r:=resp.(*Reply)
  switch step{
  case 2: // idle at 5s
   if _,err:=os.Stat(marker);err!=nil{t.Fatal(err)}
   if err:=os.WriteFile(marker,[]byte("previous"),0600);err!=nil{t.Fatal(err)}
   if samples!=1{t.Fatal("extra sample at half interval")}
  case 4:
   if b,err:=os.ReadFile(marker);err!=nil||string(b)!="previous"{t.Fatal("unnecessary write")}
   r.Diagnostic=requestID
  case 5:
   data:=body.(map[string]any)
   if data["diagnostic_id"]!=requestID||data["system_events"]==nil{t.Fatal("missing diagnostic result")}
  case 6:
   if b,err:=os.ReadFile(marker);err!=nil||string(b)=="previous"{t.Fatal("manual diagnostics must refresh marker")}
   if body.(map[string]bool)["paused"]{t.Fatal("premature pause acknowledgement")}
   r.Paused=true
  case 7,8:
   if !body.(map[string]bool)["paused"]||samples!=3{t.Fatal("sampled during pause")}
   r.Paused=true
  case 9:
   if samples!=3{t.Fatal("sampled before resumption")}
  case 11:return revoked
  }
  return nil
 }
 read:=func(string,bool)(map[string]any,error){samples++;return map[string]any{},nil}
 counters:=func()map[string]*int{logs++;return map[string]*int{}}
 err:=(Config{}).loop(ctx,dir,nil,ticks,post,read,counters)
 if err!=revoked||samples!=4||logs!=2||calls!=len(expected){t.Fatalf("worker result %v, samples %d, events %d, steps %d",err,samples,logs,calls)}
}

func TestWorkerResumesWithNewSample(t *testing.T){
 ctx,cancel:=context.WithTimeout(context.Background(),2*time.Second)
 defer cancel()
 notices:=make(chan change,2)
 measurements,power:=0,0
 post:=func(_ context.Context,path string,body any,_ any)error{
  if path=="power"{
   kind:=body.(map[string]string)["kind"]
   if kind!=[]string{"suspending","resumed"}[power]{t.Fatal("power order")}
   power++
  }
  if path=="telemetry"{
   if measurements==1{
    notices<-change{"suspending",time.Now()}
    notices<-change{"resumed",time.Now()}
   }else{return revoked}
  }
  return nil
 }
 read:=func(string,bool)(map[string]any,error){measurements++;return map[string]any{},nil}
 err:=(Config{}).loop(ctx,t.TempDir(),notices,nil,post,read,func()map[string]*int{return nil})
 if err!=revoked||measurements!=2||power!=2{t.Fatal("no immediate report after resume")}
}
