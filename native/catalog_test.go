package main
import "testing"
func TestLocalCatalog(t *testing.T){
 for _,key:=range []string{"","unknown","winget","python extra","https://invalid.invalid/","VSCODE"} {
  if _,ok:=(ticket{nonce(),key}).lookup();ok{t.Fatal("not a supported product")}
 }
 if _,ok:=(ticket{"bad-id","python"}).lookup();ok{t.Fatal("bad request ID")}
 if product,ok:=(ticket{nonce(),"vscode"}).lookup();!ok||product.ID!="Microsoft.VisualStudioCode"{t.Fatal("wrong package mapping")}
}

func TestApprovedUpdates(t *testing.T) {
 for code,product:=range packages {
  args,ok:=(ticket{nonce(),"upgrade-"+code}).arguments()
  if !ok || args[0]!="upgrade" || args[2]!=product.ID || len(args)!=9 { t.Fatal(code,args) }
  args,ok=(ticket{nonce(),code}).arguments()
  if !ok || args[0]!="install" || args[len(args)-1]!="--no-upgrade" { t.Fatal(code,args) }
 }
 for _,code:=range []string{"upgrade-","upgrade-unknown","upgrade-upgrade-python","upgrade-python --all"}{
  if _,ok:=(ticket{nonce(),code}).arguments();ok{ t.Fatal(code) }
 }
}

func TestExactSelectors(t *testing.T){
 for _,code:=range []string{"name:Blender","id:Mozilla.Firefox","upgrade-id:Mozilla.Firefox","name:Notepad++"}{
  args,ok:=(ticket{nonce(),code}).arguments()
  if !ok || args[3]!="--exact" || args[4]!="--source" || args[5]!="winget" || args[8]!="--interactive"{t.Fatal(code,args)}
  if code=="name:Blender" && args[1]!="--name"{t.Fatal(args)}
 }
 for _,code:=range []string{"name:","id:--help","name:https://example.org","id:local file","name:App --silent","name:a/b","name:a\nb","upgrade-name:-a","name:folder\\file"}{
  if _,ok:=(ticket{nonce(),code}).arguments();ok{t.Fatal(code)}
 }
}
