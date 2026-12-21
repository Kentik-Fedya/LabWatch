package main
import "testing"
func TestLocalCatalog(t *testing.T){
 for _,key:=range []string{"","unknown","winget","python extra","https://invalid.invalid/","VSCODE"} {
  if _,ok:=(ticket{nonce(),key}).lookup();ok{t.Fatal("not a supported product")}
 }
 if _,ok:=(ticket{"bad-id","python"}).lookup();ok{t.Fatal("bad request ID")}
 if product,ok:=(ticket{nonce(),"vscode"}).lookup();!ok||product.ID!="Microsoft.VisualStudioCode"{t.Fatal("wrong package mapping")}
}
