//go:build !windows

package main
import "os"
func materialDir(path string)bool{st,err:=os.Lstat(path);return err==nil&&st.IsDir()}
func markHandout(path string)bool{return true}
