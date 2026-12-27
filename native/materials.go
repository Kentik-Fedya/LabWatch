package main

import (
 "bytes"
 "context"
 "crypto/sha256"
 "encoding/hex"
 "errors"
 "io"
 "os"
 "path/filepath"
 "regexp"
 "strings"
 "unicode/utf8"
)

// Only inert lesson materials in a fixed, installer-created directory.
// Never open the files, launch programs, or write outside this folder.
const lessonRoot="LabWatch Materials"
const lessonMax=5*1024*1024
type handout struct { Name string; Size int; SHA256 string }
type lessonIndex struct { Folder string; Files []handout }
var segment=regexp.MustCompile(`^[A-Za-zА-Яа-яЁё0-9_][A-Za-zА-Яа-яЁё0-9_ .()\-]{0,71}$`)
var reservedName=regexp.MustCompile(`(?i)^(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])$`)
var checksum=regexp.MustCompile("^[a-f0-9]{64}$")
func safeSegment(s string)bool{
 return segment.MatchString(s) && !strings.Contains(s,"..") && !strings.HasSuffix(s,".") && !strings.HasSuffix(s," ") &&
   !reservedName.MatchString(strings.TrimSpace(strings.Split(s,".")[0])) && filepath.IsLocal(s) && filepath.Base(s)==s
}
func validLesson(l lessonIndex)bool{
 if !safeSegment(l.Folder)||utf8.RuneCountInString(l.Folder)>60||len(l.Files)>10{return false}
 used:=map[string]bool{}
 total:=0
 for _,f:=range l.Files{
  k:=strings.ToLower(f.Name)
  if !safeSegment(f.Name)||used[k]||f.Size<=0||f.Size>lessonMax-total||!checksum.MatchString(f.SHA256){return false}
  switch filepath.Ext(k){case ".png",".jpeg",".jpg",".txt",".pdf":default:return false}
  total+=f.Size;used[k]=true
 }
 return true
}
func lessonDigest(data []byte)string{v:=sha256.Sum256(data);return hex.EncodeToString(v[:])}
func validContent(f handout,data []byte)bool{
 if f.Size!=len(data)||lessonDigest(data)!=f.SHA256{return false}
 switch strings.ToLower(filepath.Ext(f.Name)){
 case ".png":return bytes.HasPrefix(data,[]byte("\x89PNG\r\n\x1a\n"))
 case ".jpg",".jpeg":return bytes.HasPrefix(data,[]byte{255,216,255})
 case ".pdf":return bytes.HasPrefix(data,[]byte("%PDF-"))
 case ".txt":return utf8.Valid(data)&&bytes.IndexByte(data,0)<0
 }
 return false
}
func saveHandout(dir string,f handout,data []byte)string{
 if !safeSegment(f.Name)||!validContent(f,data)||!materialDir(dir){return "failed"}
 target:=filepath.Join(dir,f.Name)
 if st,err:=os.Lstat(target);err==nil{
  if !st.Mode().IsRegular()||st.Size()!=int64(f.Size){return "conflict"}
  old,err:=os.Open(target);if err!=nil{return "failed"};defer old.Close()
  b,err:=io.ReadAll(io.LimitReader(old,int64(f.Size+1)))
  if err==nil&&bytes.Equal(b,data){return "saved"}
  return "conflict"
 }else if !os.IsNotExist(err){return "failed"}
 file,err:=os.CreateTemp(dir,".lesson-*.tmp");if err!=nil{return "failed"}
 tmp:=file.Name();defer os.Remove(tmp)
 _,err=file.Write(data)
 if file.Close()!=nil||err!=nil||!markHandout(tmp){return "failed"}
 // Publish atomically without replacing an existing document.
 if err=os.Link(tmp,target);err!=nil{if os.IsExist(err){return "conflict"};return "failed"}
 return "saved"
}

func deliverLesson(ctx context.Context,root,id string,post exchange)error{
 if !actionID.MatchString(id)||!materialDir(root){return errors.New("materials unavailable")}
 var plan lessonIndex
 if err:=post(ctx,"materials",map[string]string{"lesson":id},&plan);err!=nil{return err}
 finish:=func(status string)error{return post(ctx,"materials",map[string]string{"lesson":id,"result":status},&Reply{})}
 if !validLesson(plan){return finish("failed")}
 dir:=filepath.Join(root,plan.Folder)
 if err:=os.Mkdir(dir,0750);err!=nil&&!os.IsExist(err){return finish("failed")}
 if !materialDir(dir){return finish("conflict")}
 for idx,f:=range plan.Files{
  data:=make([]byte,0,f.Size)
  for len(data)<f.Size{
   if ctx.Err()!=nil{return ctx.Err()}
   var part struct{ Data []byte }
   req:=map[string]any{"lesson":id,"index":idx,"offset":len(data)}
   if err:=post(ctx,"materials",req,&part);err!=nil{return err}
   if len(part.Data)!=min(36864,f.Size-len(data)){return finish("failed")}
   data=append(data,part.Data...)
  }
  if ctx.Err()!=nil{return ctx.Err()}
  if status:=saveHandout(dir,f,data);status!="saved"{return finish(status)}
 }
 return finish("saved")
}
