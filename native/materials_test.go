package main

import (
 "context"
 "encoding/json"
 "os"
 "path/filepath"
 "strings"
 "testing"
)

func TestHandoutDelivery(t *testing.T){
 root:=t.TempDir()
 content:=[]byte(strings.Repeat("Школа",4800))
 id:=nonce()
 doc:=handout{Name:"Задачи 1.txt",Size:len(content),SHA256:lessonDigest(content)}
 plan:=lessonIndex{"Алгебра",[]handout{doc}}
 var status string
 post:=func(_ context.Context,endpoint string,req any,out any)error{
  if endpoint!="materials"{t.Fatal(endpoint)}
  b,_:=json.Marshal(req)
  var q struct{Lesson,Result string;Index *int;Offset int}
  if json.Unmarshal(b,&q)!=nil || q.Lesson!=id {t.Fatal("invalid lesson request")}
  if q.Result!=""{status=q.Result;return nil}
  if q.Index==nil{*out.(*lessonIndex)=plan;return nil}
  b,_=json.Marshal(map[string][]byte{"data":content[q.Offset:min(len(content),q.Offset+36864)]})
  return json.Unmarshal(b,out)
 }
 for i:=0;i<2;i++{
  status=""
  if err:=deliverLesson(context.Background(),root,id,post);err!=nil||status!="saved"{t.Fatal(status,err)}
 }
 path:=filepath.Join(root,plan.Folder,doc.Name)
 b,err:=os.ReadFile(path)
 if err!=nil||string(b)!=string(content){t.Fatal("wrong file")}
 if err=os.WriteFile(path,[]byte("keep"),0600);err!=nil{t.Fatal(err)}
 if err=deliverLesson(context.Background(),root,id,post);err!=nil||status!="conflict"{t.Fatal(status,err)}
 b,_=os.ReadFile(path);if string(b)!="keep"{t.Fatal("overwritten")}
}
func TestHandoutBoundaries(t *testing.T){
 f:=handout{"test.txt",2,lessonDigest([]byte("ok"))}
 if validContent(f,[]byte("no")){t.Fatal("digest mismatch ignored")}
 for _,name:=range []string{"bad.exe","../a.txt","NUL.txt","abc.cmd","a.txt:stream","x.html","foo\\bar.txt","name.lnk","ab.bat"}{
  f.Name=name
  if validLesson(lessonIndex{"Урок",[]handout{f}}){t.Fatal(name)}
 }
 for _,folder:=range []string{"..","/","..\\a","x/y","CON","C:","dir."}{
  if validLesson(lessonIndex{Folder:folder}){t.Fatal(folder)}
 }
}
