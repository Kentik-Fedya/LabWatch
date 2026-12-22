package main

import "strings"
// This catalog is compiled into the local IT tool. No text from chat is a
// command, a filename, an argument, a download URL or an installer switch.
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
 app,ok:=packages[strings.TrimPrefix(t.Code,"upgrade-")]
 return app,ok && actionID.MatchString(t.ID)
}

// Only exact package IDs from the built-in catalog reach WinGet.
func (t ticket) arguments() ([]string, bool) {
 app,ok:=t.lookup()
 if !ok{return nil,false}
 args:=[]string{"install","--id",app.ID,"--exact","--source","winget","--scope","machine","--interactive"}
 if strings.HasPrefix(t.Code,"upgrade-"){args[0]="upgrade"}else{args=append(args,"--no-upgrade")}
 return args,true
}
