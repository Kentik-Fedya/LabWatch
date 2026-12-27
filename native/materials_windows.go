package main

import (
 "os"
 "path/filepath"
 "unsafe"
 "golang.org/x/sys/windows"
)

func materialDir(path string)bool{return plainDir(path)}
func markHandout(path string)bool{
 return os.WriteFile(path+":Zone.Identifier",[]byte("[ZoneTransfer]\r\nZoneId=3\r\n"),0600)==nil
}
func prepareMaterials(base,sid string)error{
 dir:=filepath.Join(base,lessonRoot)
 // Program Files is managed by Windows administrators. Preserve handouts
 // across upgrades. Students have read-only access, separate from credentials.
 if plainDir(dir){return nil}
 sd,err:=windows.SecurityDescriptorFromString("D:P(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)(A;OICI;0x1301bf;;;"+sid+")(A;CI;GRGX;;;BU)(A;OIIO;GR;;;BU)")
 if err!=nil{return err}
 var a windows.SecurityAttributes
 a.Length=uint32(unsafe.Sizeof(a));a.SecurityDescriptor=sd
 p,err:=windows.UTF16PtrFromString(dir);if err!=nil{return err}
 return windows.CreateDirectory(p,&a)
}

// Separate from handouts and credentials. Windows Users receive read/execute only.
func prepareApps(base,sid string)error{
 dir:=filepath.Join(base,appFolder)
 if plainDir(dir){return nil}
 sd,err:=windows.SecurityDescriptorFromString("D:P(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)(A;OICI;0x1301bf;;;"+sid+")(A;OICI;GRGX;;;BU)")
 if err!=nil{return err}
 var a windows.SecurityAttributes
 a.Length=uint32(unsafe.Sizeof(a));a.SecurityDescriptor=sd
 p,err:=windows.UTF16PtrFromString(dir);if err!=nil{return err}
 return windows.CreateDirectory(p,&a)
}
