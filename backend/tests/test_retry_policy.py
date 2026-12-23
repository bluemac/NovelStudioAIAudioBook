import httpx
import pytest
from backend.jobs.retry import safe_read


def test_transient_reads_back_off_and_permanent_errors_do_not_retry():
    calls=[];sleeps=[]
    def transient():
        calls.append(1)
        if len(calls)<3: raise httpx.ReadTimeout('timeout')
        return 'ok'
    assert safe_read(transient,lambda:None,sleeps.append,'failed')=='ok'
    assert len(calls)==3 and sleeps==[1,2]
    request=httpx.Request('GET','http://localhost')
    response=httpx.Response(400,request=request)
    calls.clear()
    def permanent(): calls.append(1);raise httpx.HTTPStatusError('bad',request=request,response=response)
    with pytest.raises(httpx.HTTPStatusError): safe_read(permanent,lambda:None,sleeps.append,'failed')
    assert len(calls)==1


def test_cancel_interrupts_retry_before_another_read():
    calls=[];checks=[]
    def cancel():
        checks.append(1)
        if len(checks)>1: raise InterruptedError('cancelled')
    def transient(): calls.append(1);raise httpx.ReadTimeout('timeout')
    with pytest.raises(InterruptedError): safe_read(transient,cancel,lambda _:None,'failed')
    assert len(calls)==1
