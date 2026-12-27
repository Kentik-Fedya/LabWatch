package main
import (
 "archive/zip"
 "bytes"
 "context"
 "encoding/hex"
 "os"
 "path/filepath"
 "strings"
 "testing"
)
func TestOnlyCompiledEditions(t *testing.T){
 id:=strings.Repeat("a",32)
 if len(editions)!=9{t.Fatal("unexpected catalog")}
 for key,app:=range editions{
  digest,err:=hex.DecodeString(app.Hash)
  if err!=nil||(len(digest)!=32&&len(digest)!=64)||!strings.HasPrefix(app.URL,"https://")||!filepath.IsLocal(app.Entry)||!filepath.IsLocal(key){t.Fatal(key)}
  job:=ticket{id,"zip:"+key+":"+app.Hash}
  if _,_,ok:=job.edition();!ok{t.Fatal(key)}
  if _,ok:=job.arguments();ok{t.Fatal("interactive path accepted ZIP ticket")}
  job.Code+="0"
  if _,_,ok:=job.edition();ok{t.Fatal("different hash accepted")}
 }
 for _,bad:=range []string{"id:Microsoft.VisualStudioCode","vscode","zip:../../test:123","https://example.invalid/"}{
  if _,_,ok:=(ticket{id,bad}).edition();ok{t.Fatal(bad)}
 }
}
func TestClassroomEdition(t *testing.T){
 for _,name:=range []string{"normal","corrupt","escape","alternate","refused","missing"}{
  t.Run(name,func(t *testing.T){
   cache,root:=t.TempDir(),t.TempDir()
   var data bytes.Buffer
   w:=zip.NewWriter(&data)
   path:="bin/editor.exe"
   if name=="escape"{path="../other"}
   if name=="alternate"{path="test:zone"}
   if name=="missing"{path="bin/another"}
   f,err:=w.Create(path);if err!=nil{t.Fatal(err)}
   if _,err=f.Write([]byte("fixture, not an executable"));err!=nil{t.Fatal(err)}
   if err=w.Close();err!=nil{t.Fatal(err)}
   app:=editionInfo{Hash:lessonDigest(data.Bytes()),Entry:"bin/editor.exe"}
   if name=="corrupt"{app.Hash=strings.Repeat("0",64)}
   count:=0
   fetch:=func(ctx context.Context,app editionInfo,f *os.File)string{
    count++
    if _,err:=f.Write(data.Bytes());err!=nil{t.Fatal(err)}
    return ""
   }
   run:=func()string{return prepareEdition(context.Background(),cache,root,"editor",app,fetch,func()bool{return name!="refused"})}
   result:=run()
   if name=="normal"{
    if result!="finished"||run()!="finished"||count!=1{t.Fatal(result,count)}
    if !hasEntry(filepath.Join(root,"editor"),app){t.Fatal("missing")}
   }else if files,err:=os.ReadDir(root);err!=nil||len(files)!=0||result=="finished"{t.Fatal(result,files)}
   if files,err:=os.ReadDir(cache);err!=nil||len(files)!=0{t.Fatal("cache",files)}
  })
 }
}
