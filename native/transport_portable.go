//go:build !windows

// Portable HTTP transport for the isolated loopback integration tests.
package main

import (
 "bytes"
 "context"
 "io"
 "net/http"
 "time"
)
var client=&http.Client{Timeout:15*time.Second, Transport:&http.Transport{TLSHandshakeTimeout:10*time.Second},
 CheckRedirect:func(*http.Request,[]*http.Request)error{return http.ErrUseLastResponse}}

func platformRequest(ctx context.Context,method,target string,body []byte,token string)(int,[]byte,error){
 req,err:=http.NewRequestWithContext(ctx,method,target,bytes.NewReader(body))
 if err!=nil{return 0,nil,err}
 if method=="POST"{req.Header.Set("Content-Type","application/json")}
 if token!=""{req.Header.Set("Authorization","Bearer "+token)}
 resp,err:=client.Do(req)
 if err!=nil{return 0,nil,err}
 defer resp.Body.Close()
 data,err:=io.ReadAll(io.LimitReader(resp.Body,maxReply+1))
 return resp.StatusCode,data,err
}
