package main

import (
 "regexp"
 "strings"
 "unicode/utf8"
)

// No shell. The local administrator sees the exact selector and approves
// each operation in the foreground. Never run this from the service loop.
var productName = regexp.MustCompile(`^[A-Za-z0-9А-Яа-яЁё][A-Za-z0-9А-Яа-яЁё .+#_-]{0,59}$`)
var productID = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_+-]*([.][A-Za-z0-9][A-Za-z0-9_+-]*)+$`)
type packageInfo struct {Display string; ID string}
var packages=map[string]packageInfo{
 "vscode":{"Visual Studio Code","Microsoft.VisualStudioCode"},
 "python":{"Python 3.13","Python.Python.3.13"},
 "7zip":{"7-Zip","7zip.7zip"},
 "git":{"Git","Git.Git"},
 "vlc":{"VLC","VideoLAN.VLC"},
}
type ticket struct{ID string;Code string}
func (t ticket) lookup()(packageInfo,bool){
 if !actionID.MatchString(t.ID){return packageInfo{},false}
 code:=strings.TrimPrefix(t.Code,"upgrade-")
 if app,ok:=packages[code];ok{return app,true}
 field,value,ok:=strings.Cut(code,":")
 if !ok || !utf8.ValidString(value) || !productName.MatchString(value) || strings.Contains(value," --") || strings.TrimSpace(value)!=value {return packageInfo{},false}
 if field=="id" && productID.MatchString(value){return packageInfo{value,value},true}
 if field=="name"{return packageInfo{value,value},true}
 return packageInfo{},false
}

func (t ticket) arguments() ([]string, bool) {
 app,ok:=t.lookup()
 if !ok{return nil,false}
 selector:="--id"
 if strings.HasPrefix(strings.TrimPrefix(t.Code,"upgrade-"),"name:"){selector="--name"}
 args:=[]string{"install",selector,app.ID,"--exact","--source","winget","--scope","machine","--interactive"}
 if strings.HasPrefix(t.Code,"upgrade-"){args[0]="upgrade"}else{args=append(args,"--no-upgrade")}
 return args,true
}
