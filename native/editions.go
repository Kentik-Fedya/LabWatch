package main

// Classroom ZIP editions. No installer, shell, launch, association, PATH
// or startup changes. The server cannot select URLs or destination paths.
import (
 "archive/zip"
 "context"
 "crypto/sha256"
 "crypto/sha512"
 _ "embed"
 "encoding/hex"
 "encoding/json"
 "errors"
 "hash"
 "io"
 "net/http"
 "os"
 "path/filepath"
 "strings"
 "time"
)

//go:embed apps.json
var editionJSON []byte
type editionInfo struct { URL,Hash,Entry string }
var editions = func() map[string]editionInfo{
 var m map[string]editionInfo
 if err:=json.Unmarshal(editionJSON,&m);err!=nil{panic(err)}
 return m
}()
const appFolder="LabWatch Apps"
const maxArchive=900<<20
const maxExpanded=3<<30

func (t ticket) edition()(string,editionInfo,bool){
 parts:=strings.Split(t.Code,":")
 if !actionID.MatchString(t.ID)||len(parts)!=3||parts[0]!="zip"{return "",editionInfo{},false}
 app,ok:=editions[parts[1]]
 return parts[1],app,ok&&app.Hash==parts[2]
}

func appFetch(ctx context.Context,app editionInfo,file *os.File)string{
 client:=&http.Client{Timeout:9*time.Minute,CheckRedirect:func(req *http.Request,via []*http.Request)error{
  if len(via)>4||req.URL.Scheme!="https"||req.URL.User!=nil{return http.ErrUseLastResponse}
  switch req.URL.Host{
  case "release-assets.githubusercontent.com","objects.githubusercontent.com","www.sumatrapdfreader.org","files.sumatrapdfreader.org","download.geogebra.org","cdn.geogebra.org","download.blender.org","vscode.download.prss.microsoft.com","dl.google.com":
   return nil
  }
  return http.ErrUseLastResponse
 }}
 req,err:=http.NewRequestWithContext(ctx,http.MethodGet,app.URL,nil)
 if err!=nil||req.URL.Scheme!="https"{return "failed"}
 req.Header.Set("Accept-Encoding","identity")
 resp,err:=client.Do(req)
 if err!=nil{return "network"}
 defer resp.Body.Close()
 if resp.StatusCode!=200||resp.ContentLength>maxArchive{return "network"}
 if file.Truncate(0)!=nil{return "storage"}
 if _,err=file.Seek(0,0);err!=nil{return "storage"}
 n,err:=io.Copy(file,io.LimitReader(resp.Body,maxArchive+1))
 if err!=nil{
  var disk *os.PathError
  if errors.As(err,&disk){return "storage"}
  return "network"
 }
 if n<=0||n>maxArchive{return "integrity"}
 return ""
}
func unpackEdition(ctx context.Context,file *os.File,tmp string,app editionInfo)string{
 if _,err:=file.Seek(0,0);err!=nil{return "storage"}
 var h hash.Hash=sha256.New()
 if len(app.Hash)==128{h=sha512.New()}
 size,err:=io.Copy(h,io.LimitReader(file,maxArchive+1))
 if err!=nil||size>maxArchive||hex.EncodeToString(h.Sum(nil))!=app.Hash{return "integrity"}
 z,err:=zip.NewReader(file,size)
 if err!=nil||len(z.File)>60000{return "integrity"}
 var total uint64
 for _,f:=range z.File{
  if ctx.Err()!=nil{return "failed"}
  name:=strings.TrimSuffix(f.Name,"/")
  if !filepath.IsLocal(name)||strings.ContainsAny(name,":\\")||strings.ContainsRune(name,0){return "integrity"}
  for _,part:=range strings.Split(name,"/"){
   if part==""||strings.HasSuffix(part,".")||strings.HasSuffix(part," "){return "integrity"}
  }
  if f.FileInfo().IsDir(){continue}
  if !f.Mode().IsRegular()||f.UncompressedSize64>maxExpanded-total{return "integrity"}
  total+=f.UncompressedSize64
  // Shared read-only edition must keep settings in the user's profile.
  if app.Entry=="notepad++.exe"&&strings.EqualFold(name,"doLocalConf.xml"){continue}
  path:=filepath.Join(tmp,filepath.FromSlash(name))
  if os.MkdirAll(filepath.Dir(path),0755)!=nil{return "storage"}
  src,err:=f.Open();if err!=nil{return "integrity"}
  dst,err:=os.OpenFile(path,os.O_WRONLY|os.O_CREATE|os.O_EXCL,0644)
  if err!=nil{src.Close();return "storage"}
  n,copyErr:=io.Copy(dst,io.LimitReader(src,int64(f.UncompressedSize64)+1))
  src.Close()
  if dst.Close()!=nil||copyErr!=nil||uint64(n)!=f.UncompressedSize64{return "storage"}
  if strings.EqualFold(filepath.Ext(name),".exe")&&!markHandout(path){return "storage"}
 }
 if !hasEntry(tmp,app){return "integrity"}
 if err:=os.WriteFile(filepath.Join(tmp,".labwatch-sha"),[]byte(app.Hash),0644);err!=nil{return "storage"}
 return ""
}
func hasEntry(dir string,app editionInfo)bool{
 f,err:=os.Lstat(filepath.Join(dir,filepath.FromSlash(app.Entry)))
 return err==nil && f.Mode().IsRegular() && f.Size()>0
}
type fetchEdition func(context.Context,editionInfo,*os.File)string
func prepareEdition(ctx context.Context,cache,root,key string,app editionInfo,fetch fetchEdition,publish func()bool)string{
 if !materialDir(root)||!materialDir(cache){return "storage"}
 final:=filepath.Join(root,key)
 if _,err:=os.Lstat(final);err==nil{
  if !materialDir(final)||!hasEntry(final,app){return "storage"}
  marker,err:=os.ReadFile(filepath.Join(final,".labwatch-sha"))
  if err!=nil||string(marker)!=app.Hash{return "storage"}
  if publish(){return "finished"}
  return "failed"
 }else if !os.IsNotExist(err){return "storage"}
 f,err:=os.CreateTemp(cache,"app-*.part")
 if err!=nil{return "storage"}
 defer func(){f.Close();os.Remove(f.Name())}()
 for n:=0;;n++{
  status:=fetch(ctx,app,f)
  if status==""{break}
  if status!="network"||n>=2{return status}
  select{case <-ctx.Done():return status; case <-time.After(time.Second<<n):}
 }
 stage,err:=os.MkdirTemp(root,".preparing-")
 if err!=nil{return "storage"}
 defer os.RemoveAll(stage)
 if status:=unpackEdition(ctx,f,stage,app);status!=""{return status}
 if ctx.Err()!=nil||!publish(){return "failed"}
 if os.Rename(stage,final)!=nil{return "storage"}
 return "finished"
}
func deliverEdition(ctx context.Context,cache string,t ticket,post exchange){
 key,app,ok:=t.edition();if !ok{return}
 report:=func(status string)error{
  var reply struct{OK bool}
  err:=post(ctx,"apps-result",map[string]string{"id":t.ID,"code":t.Code,"status":status},&reply)
  if err==nil&&!reply.OK{return conflict}
  return err
 }
 if err:=report("start");err!=nil{return}
 root:=filepath.Join(filepath.Dir(filepath.Dir(cache)),appFolder)
 work,stop:=context.WithTimeout(ctx,25*time.Minute);defer stop()
 result:=prepareEdition(work,cache,root,key,app,appFetch,func()bool{return report("publish")==nil})
 for i:=0;i<4;i++{
  err:=report(result)
  if err==nil||errors.Is(err,revoked)||errors.Is(err,conflict){return}
  select{case <-ctx.Done():return;case <-time.After(time.Second<<i):}
 }
}
